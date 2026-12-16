from __future__ import annotations

import hmac
import threading
import hashlib
import json
from functools import wraps
from backend.cancellation import current
import time
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

from backend import maintenance
from backend.execution.approval import ApprovalError, grant
from backend.execution.engine import Tools, execute
from backend.execution.file_journal import (FileJournal, append_event, acknowledge, list_runs, dismiss_undo_entry,
                                            find_interrupted, record_undo)
from backend.execution.prepare import MAX_CLASHES_SHOWN, Prepared, prepare
from backend.execution.recovery import RecoveryReport, recovery_report
from backend.execution.report import ExecutionReport
from backend.execution.undo import UndoOutcome, describe_step, run_undo
from backend.execution.undostack import UndoEntry, undo_stack
from backend.nlp.pipeline import analyze
from backend.nlp.result import NLPStatus
from backend.planner.builder import build_plan
from backend.planner.errors import PlanningError
from backend.resolution.models import FolderChoice, NameClash
from backend.schemas.plan import ExecutionPlan
from backend.security.errors import SecurityError
from backend.security.pathutil import check_absolute_text
from backend.security.paths import PathPolicy
from backend.services.context import SessionContext

MAX_INPUT_CHARS = 4000
MAX_PENDING = 10
ACTION_LABELS = {
    "search_files": "Search", "list_files": "List", "open_file": "Open",
    "create_folder": "Create folder", "create_text_file": "Create text file",
    "copy_file": "Copy file", "move_file": "Move", "rename_file": "Rename", "edit_text_file": "Edit",
    "create_zip": "Compress into ZIP", "extract_zip": "Extract ZIP",
    "move_to_recycle_bin": "Move to Recycle Bin", "copy_path_to_clipboard": "Copy path",
    "file_info": "Info", "read_text_file": "Read", "refine_results": "Work out",
}
_UNFINISHED = ("needs_approval", "executed", "choose_folder", "name_clash")   # logged later
CLASH_MODES = ("replace", "keep_both", "skip")


@dataclass
class Turn:
    """What the UI shows after one step. kind: clarify | unsupported | error | blocked |
    choose_folder | name_clash | needs_approval | executed | rejected."""
    turn_id: str
    kind: str
    message: str
    digest: str = ""                       # for needs_approval: the UI sends it back to approve
    report: ExecutionReport | None = None
    prepared: Prepared | None = None       # for needs_approval: the structured preview
    choice: FolderChoice | None = None     # for choose_folder: the candidates to pick from
    clash: NameClash | None = None         # for name_clash: what already exists
    can_search_deeper: bool = False


@dataclass
class _Pending:
    plan: ExecutionPlan
    prepared: Prepared
    created: float
    text: str
    policy: PathPolicy                     # carries the folders the user picked


@dataclass
class _PendingChoice:
    plan: ExecutionPlan
    text: str
    policy: PathPolicy
    choice: FolderChoice
    created: float


@dataclass
class _PendingClash:
    plan: ExecutionPlan
    text: str
    policy: PathPolicy
    pairs: list
    created: float


def revision(steps):
    return hashlib.sha256(json.dumps(steps, sort_keys=True).encode()).hexdigest()


def command(fn):
    @wraps(fn)
    def wrapped(self, *args, **kwargs):
        event = threading.Event()
        self._active = (kwargs.pop("request_id", None), event)
        self._cancel = event
        token = current.set(event)
        try:
            return fn(self, *args, **kwargs)
        except InterruptedError:
            return self._turn("error", "Stopped at your request. Check the latest results.")
        finally:
            self._active = None
            current.reset(token)
    return wrapped


class Assistant:
    def __init__(self, classifier, policy: PathPolicy, journal_dir, backup_dir, *,
                 tools: Tools | None = None, history=None, resolver=None,
                 pending_ttl: float = 300.0, clock: Callable[[], float] = time.time,
                 today: Callable[[], date] = date.today):
        self.classifier, self.policy = classifier, policy
        self.journal_dir, self.backup_dir = journal_dir, backup_dir
        self.tools, self.pending_ttl = tools, pending_ttl
        self.history = history
        self.resolver = resolver
        if resolver is not None:
            self.policy.resolver = resolver            # smart folder names are now on
        self._clock, self._today = clock, today
        self._pending: dict[str, _Pending] = {}
        self._choosing: dict[str, _PendingChoice] = {}
        self._clashing: dict[str, _PendingClash] = {}
        self._dropped: set[str] = set()          # questions pushed out by newer ones
        self._lock = threading.Lock()          # one execution at a time
        self._cancel = threading.Event()
        self._active = None
        self._progress: dict = {"running": False, "tasks": []}
        self._plock = threading.Lock()
        self.context = SessionContext()
        self.policy.recent_provider = self.context.paths   # lets a bare name match recent files

    # ----------------------------------------------------------- helpers
    @staticmethod
    def _turn(kind: str, message: str, **kw) -> Turn:
        return Turn(uuid.uuid4().hex, kind, message, **kw)

    def _gone(self, turn_id: str) -> Turn:
        """Why a waiting question can no longer be answered."""
        if turn_id in self._dropped:
            return self._turn("error", "That question was replaced because too many were waiting "
                                       f"({MAX_PENDING} at a time). Nothing was done. Please ask again.")
        return self._turn("error", "That question is no longer waiting for an answer. "
                                   "It may have expired.")

    def _purge(self) -> None:
        now = self._clock()
        for store in (self._pending, self._choosing, self._clashing):
            for tid in [t for t, p in store.items() if now - p.created > self.pending_ttl]:
                del store[tid]
            while len(store) > MAX_PENDING:
                dropped = min(store, key=lambda t: store[t].created)
                del store[dropped]
                self._dropped.add(dropped)               # remember WHY it's gone
                if len(self._dropped) > 200:
                    self._dropped.clear()

    # -------------------------------------------------------------- steps
    @command
    def handle(self, text, *, deep_search=False) -> Turn:
        """Text in. Nothing is changed here unless the plan needs no approval."""
        turn = self._handle(text, deep_search=deep_search)
        if turn.kind not in _UNFINISHED:
            self._log(text, turn)
        return turn

    def _handle(self, text, *, deep_search=False) -> Turn:
        self._purge()
        if not isinstance(text, str) or not text.strip():
            return self._turn("clarify", "Please type a request.")
        if len(text) > MAX_INPUT_CHARS or "\x00" in text:
            return self._turn("error", "That request is too long or has characters I can't read.")

        previous = self.context.results()
        nlp = analyze(text, self.classifier, has_subject=self.context.subject() is not None,
                      has_results=bool(previous))
        if nlp.status != NLPStatus.OK:
            reasons = [c.reason for c in nlp.clauses if c.status != NLPStatus.OK and c.reason]
            message = " ".join(dict.fromkeys(reasons)) or "I didn't understand that."
            kind = "unsupported" if nlp.status == NLPStatus.UNSUPPORTED else "clarify"
            return self._turn(kind, message)

        try:
            plan = build_plan(nlp, today=self._today(), subject=self.context.subject())
        except PlanningError as exc:
            return self._turn("error", str(exc))
        policy = self.policy.scoped()
        position = nlp.clauses[0].entities.position
        if position:
            if position > len(previous):
                return self._turn("clarify", "That position is outside the previous results.")
            previous = previous[position-1:position]
        policy.previous = previous
        if self.resolver is not None:
            policy.resolver = self.resolver.for_request(deep_search)
        turn = self._continue(text, plan, policy)
        if turn.kind in ("blocked", "choose_folder") and self.resolver is not None:
            turn.can_search_deeper = policy.resolver.can_search_deeper
        return turn

    def _continue(self, text: str, plan: ExecutionPlan, policy: PathPolicy) -> Turn:
        """Prepare a plan and decide what happens next: ask which folder, ask about name clashes,
        ask for approval, run it, or refuse. Used for a new request and again after each answer."""
        try:
            prepared = prepare(plan, policy)
        except PlanningError as exc:
            return self._turn("error", str(exc))
        if prepared.choices:
            return self._ask(text, plan, prepared, policy)
        if prepared.clash is not None:
            return self._ask_clash(text, plan, prepared, policy)
        if not prepared.ok:
            return self._turn("blocked", "I can't do that:\n"
                              + "\n".join(f"- {p}" for p in prepared.problems))
        if not prepared.operations and policy.clash_decisions and all(
                mode == "skip" for mode in policy.clash_decisions.values()):
            return self._turn("rejected", "Everything was skipped, so nothing was changed.")
        if not prepared.needs_approval:
            return self._run(plan, None, text, prepared, policy)
        turn = self._turn("needs_approval", prepared.summary(), digest=prepared.digest,
                          prepared=prepared)
        self._pending[turn.turn_id] = _Pending(plan, prepared, self._clock(), text, policy)
        self._purge()
        return turn

    def _ask(self, text: str, plan: ExecutionPlan, prepared: Prepared, policy: PathPolicy) -> Turn:
        choice = prepared.choices[0]               # one question at a time
        if choice.key in policy.choices:           # already answered: never ask in a loop
            return self._turn("blocked", "I can't do that:\n"
                              + "\n".join(f"- {p}" for p in prepared.problems))
        turn = self._turn("choose_folder", choice.message, choice=choice)
        self._choosing[turn.turn_id] = _PendingChoice(plan, text, policy, choice, self._clock())
        self._purge()
        return turn

    def _ask_clash(self, text: str, plan: ExecutionPlan, prepared: Prepared,
                   policy: PathPolicy) -> Turn:
        decided = {(s, e) for (s, e) in policy.clash_decisions}
        if all(pair in decided for pair in prepared.clash_pairs):   # answered already: never loop
            return self._turn("blocked", "I can't do that:\n"
                              + "\n".join(f"- {p}" for p in prepared.problems))
        turn = self._turn("name_clash", prepared.clash.message, clash=prepared.clash)
        self._clashing[turn.turn_id] = _PendingClash(plan, text, policy,
                                                     list(prepared.clash_pairs), self._clock())
        self._purge()
        return turn

    @command
    def resolve_clash(self, turn_id: str, mode, per_item=None) -> Turn:
        """The user chose what to do about name clashes. `mode` applies to all the clashes that
        were shown; `per_item` (a list of modes, one per clash, same order) overrides it for
        individual files. Each choice is checked against what was actually offered."""
        self._purge()
        pending = self._clashing.get(turn_id)
        if pending is None:
            return self._gone(turn_id)
        if mode == "cancel":
            del self._clashing[turn_id]
            turn = self._turn("rejected", "Cancelled. Nothing was changed.")
            self._log(pending.text, turn, plan_id=pending.plan.plan_id)
            return turn
        if mode not in CLASH_MODES:
            return self._turn("error", "That isn't one of the choices I offered. "
                                       "Nothing was done.")
        if mode == "replace" and len(pending.pairs) > MAX_CLASHES_SHOWN:
            return self._turn("error", f"There are {len(pending.pairs)} clashes and I can only show "
                                       f"{MAX_CLASHES_SHOWN}. I won't replace files you can't see. "
                                       "Choose 'Keep both', or move fewer files.")
        chosen = [mode] * len(pending.pairs)
        if per_item is not None:
            if (not isinstance(per_item, list) or len(per_item) > len(pending.pairs)
                    or any(m not in CLASH_MODES for m in per_item)):
                return self._turn("error", "Those choices don't match the files I asked about. "
                                           "Nothing was done.")
            chosen[: len(per_item)] = per_item                  # files beyond the shown ones use `mode`
        if "replace" in chosen[: ] and len(pending.pairs) > MAX_CLASHES_SHOWN:
            hidden = chosen[MAX_CLASHES_SHOWN:]
            if "replace" in hidden:
                return self._turn("error", "I won't replace files you can't see. Choose 'Keep both' "
                                           "or 'Skip' for the rest.")
        del self._clashing[turn_id]
        decisions = dict(zip(pending.pairs, chosen))
        policy = pending.policy.with_clash_decisions(decisions)
        turn = self._continue(pending.text, pending.plan, policy)
        if turn.kind not in _UNFINISHED:
            self._log(pending.text, turn, plan_id=pending.plan.plan_id)
        return turn

    @command
    def choose(self, turn_id: str, index) -> Turn:
        """The user picked one of the folders offered by a choose_folder turn. The index
        refers to the server's own list, so a client can't supply a path."""
        self._purge()
        pending = self._choosing.get(turn_id)
        if pending is None:
            return self._gone(turn_id)
        candidates = pending.choice.candidates
        if type(index) is not int or not 0 <= index < len(candidates):
            return self._turn("error", "That isn't one of the folders I offered. "
                                       "Nothing was done.")
        del self._choosing[turn_id]                # one answer, one use
        picked = candidates[index]
        try:                                       # it may have been deleted or changed since
            real = self.policy.check(picked.path, mutating=False, must_exist=True)
            if not real.is_dir():
                raise SecurityError(f"'{real}' isn't a folder.")
        except SecurityError as exc:
            turn = self._turn("error", f"{exc} Nothing was changed.")
            self._log(pending.text, turn, plan_id=pending.plan.plan_id)
            return turn
        if self.resolver is not None:
            self.resolver.memory.remember(pending.choice.key, str(real))
        policy = pending.policy.with_choices({pending.choice.key: str(real)})
        turn = self._continue(pending.text, pending.plan, policy)
        if turn.kind not in _UNFINISHED:
            self._log(pending.text, turn, plan_id=pending.plan.plan_id)
        return turn

    @command
    def approve(self, turn_id: str, digest: str) -> Turn:
        """The user approved exactly what they were shown (identified by its digest)."""
        self._purge()
        pending = self._pending.get(turn_id)
        if pending is None:
            return self._gone(turn_id)
        if not hmac.compare_digest(str(digest or "").encode(), pending.prepared.digest.encode()):
            return self._turn("error", "That approval doesn't match what was shown. "
                                       "Nothing was done.")
        del self._pending[turn_id]               # one approval, one run
        return self._run(pending.plan, grant(pending.prepared), pending.text,
                         pending.prepared, pending.policy)

    def reject(self, turn_id: str) -> None:
        pending = self._pending.pop(turn_id, None)
        if pending is not None:
            self._log(pending.text, self._turn("rejected", "You rejected this request. "
                                                           "Nothing was changed."),
                      plan_id=pending.plan.plan_id)
            return
        clashing = self._clashing.pop(turn_id, None)
        if clashing is not None:
            self._log(clashing.text, self._turn("rejected", "Cancelled. Nothing was changed."),
                      plan_id=clashing.plan.plan_id)
            return
        waiting = self._choosing.pop(turn_id, None)
        if waiting is not None:
            self._log(waiting.text, self._turn("rejected", "No folder was chosen. "
                                                           "Nothing was changed."),
                      plan_id=waiting.plan.plan_id)

    def request_cancel(self, request_id=None):
        active = self._active
        if active and (request_id is None or request_id == active[0]):
            active[1].set()
            return True
        return False

    def _log(self, text, turn: Turn, *, plan_id: str = "", journal: str | None = None) -> None:
        """Save to history. A history problem becomes a warning, never a failure."""
        if self.history is None or not isinstance(text, str) or not text.strip():
            return
        report = turn.report
        problem = self.history.record(
            request=text, kind=turn.kind, status=report.status.value if report else turn.kind,
            summary=report.summary(private=False) if report else turn.message,
            plan_id=plan_id or (report.plan_id if report else ""),
            journal=journal, changed=bool(report and report.changed_something))
        if problem and report is not None:
            report.warnings.append(problem)

    # ----------------------------------------------------------- progress
    def progress(self) -> dict:
        """What the running request is doing right now. Safe to call at any time."""
        with self._plock:
            return {"running": self._progress["running"],
                    "tasks": [dict(t) for t in self._progress["tasks"]]}

    def _progress_begin(self, plan: ExecutionPlan, prepared: Prepared) -> None:
        counts: dict[str, int] = {}
        for op in prepared.operations:
            counts[op.task_id] = counts.get(op.task_id, 0) + 1
        tasks = []
        for t in plan.tasks:
            label = ACTION_LABELS.get(t.action, t.action)
            if counts.get(t.task_id, 0) > 1:
                label += f" ({counts[t.task_id]} items)"
            tasks.append({"task_id": t.task_id, "label": label, "status": "pending"})
        with self._plock:
            self._progress = {"running": True, "tasks": tasks}

    def _progress_update(self, task_id: str, status: str) -> None:
        with self._plock:
            for t in self._progress["tasks"]:
                if t["task_id"] == task_id:
                    t["status"] = status

    def _progress_end(self) -> None:
        with self._plock:
            self._progress["running"] = False

    def _run(self, plan: ExecutionPlan, approval, text: str, prepared: Prepared,
             policy: PathPolicy) -> Turn:
        if not self._lock.acquire(blocking=False):
            return self._turn("error", "Another request is still running. Please wait for it.")
        try:
            self._progress_begin(plan, prepared)
            journal = FileJournal(self.journal_dir)
            try:
                report = execute(plan, policy, approval, tools=self.tools, journal=journal,
                                 backup_dir=self.backup_dir, cancel=self._cancel.is_set,
                                 on_progress=self._progress_update, read_snapshot=prepared)
            except (ApprovalError, PlanningError) as exc:
                turn = self._turn("error", f"{exc} Nothing was changed.")
                self._log(text, turn, plan_id=plan.plan_id)
                return turn
            except OSError as exc:
                turn = self._turn("error", f"I couldn't start the safety journal ({exc}). "
                                           "Nothing was changed.")
                self._log(text, turn, plan_id=plan.plan_id)
                return turn
            self.context.note_report(report)     # remember only what really happened
            turn = self._turn("executed", report.summary(), report=report)
            self._log(text, turn, plan_id=plan.plan_id,
                      journal=journal.path.name if journal.path else None)
            return turn
        finally:
            self._progress_end()
            self._lock.release()

    # --------------------------------------------------------- housekeeping
    def storage_info(self, days: int) -> dict:
        db_path = getattr(getattr(self.history, "db", None), "path", None)
        return maintenance.preview(self.journal_dir, self.backup_dir, db_path, days)

    def run_cleanup(self, days: int, revision=None) -> dict:
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("Another request is still running.")
        try:
            return maintenance.run(self.journal_dir, self.backup_dir, days, revision=revision)
        finally:
            self._lock.release()

    # ---------------------------------------------------- workspace and memory
    def workspace_info(self) -> dict:
        if self.resolver is None:
            return {"available": False, "path": None, "valid": False}
        raw = self.resolver.workspace.get()
        valid = False
        if raw:
            try:
                valid = self.policy.check(raw, mutating=False, must_exist=True).is_dir()
            except SecurityError:
                valid = False
        return {"available": True, "path": raw, "valid": valid}

    def set_workspace(self, text) -> dict:
        """Set (or, with an empty value, clear) the folder searched first. It must be a real
        folder inside the allowed folders, and not a whole drive."""
        if self.resolver is None:
            raise LookupError("Folder resolution isn't set up.")
        if text is None or not str(text).strip():
            self.resolver.workspace.clear()
            return self.workspace_info()
        full = Path(check_absolute_text(str(text).strip()))
        real = self.policy.check(full, mutating=False, must_exist=True)
        if not real.is_dir():
            raise SecurityError(f"'{real}' isn't a folder.")
        if real.parent == real:
            raise SecurityError("Please choose a folder, not a whole drive.")
        self.resolver.workspace.set(str(real))
        return self.workspace_info()

    def forget_folders(self) -> int:
        return self.resolver.memory.clear() if self.resolver is not None else 0

    # --------------------------------------------------------------- undo
    def _undo_entries(self) -> list[UndoEntry]:
        """Changes that can still be undone, newest first, rebuilt from the safety journals.
        That is why undo still works after the app was closed and opened again."""
        return undo_stack(self.journal_dir, self.backup_dir)

    def undo_snapshot(self):
        entries = self._undo_entries()
        if not entries:
            return {"steps": [], "entries": []}
        steps = entries[0].steps
        return {"steps": [describe_step(s) for s in steps],
                "entries": self.undo_entries(entries), "revision": revision(steps)}

    def undo_entries(self, entries=None) -> list[dict]:
        if entries is None:
            entries = self._undo_entries()
        return [{"run_id": e.run_id, "started_at": e.started_at, "title": e.title,
                 "steps": len(e.steps), "partial": e.partial} for e in entries]

    def undo_preview(self) -> list[str]:
        entries = self._undo_entries()
        return [describe_step(s) for s in entries[0].steps] if entries else []

    def undo_last(self, *, confirmed: bool = False, expected=None) -> list[UndoOutcome]:
        """Reverse the newest change that can still be undone. The UI must show
        undo_preview() and ask first. Steps that fail stay on the list for a retry."""
        if not confirmed:
            raise PermissionError("Undo needs explicit confirmation.")
        entries = self._undo_entries()
        if not entries:
            if expected is not None:
                raise RuntimeError("Undo preview expired.")
            return []
        top = entries[0]
        if expected is not None and expected != (top.run_id, revision(top.steps)):
            raise RuntimeError("Undo preview changed. Review the latest change.")
        return self._journaled_undo(top.path, top.steps)

    def _journaled_undo(self, path, steps):
        outcomes = []
        # Restoring an edit atomically creates a new file ID. Only trust replacements
        # explicitly recorded by a successful restore on this path.
        replacements = {}

        def remember(step, restored):
            if restored and step.get("op") == "restore_backup" and step.get("original_identity"):
                replacements[(step["path"], tuple(step["original_identity"]))] = restored

        runs, _ = list_runs(self.journal_dir)
        for run in runs:
            for event in run.undo_events:
                for item in event.get("results", []):
                    if item.get("status") == "undone":
                        remember(item["step"], item.get("restored_identity"))
        for step in steps:
            append_event(path, {"event": "undo_started", "step": step})
            target = step.get("path") or step.get("from")
            replacement = replacements.get((target, tuple(step.get("identity", []))))
            actual = dict(step, identity=replacement) if replacement else step
            result = self.run_undo_steps([actual], confirmed=True)
            result[0].step = step
            remember(step, result[0].restored_identity)
            record_undo(path, result)
            outcomes.extend(result)
        return outcomes

    def dismiss_undo(self, run_id) -> None:
        """Stop offering to undo one change (for example one that can never be undone). The
        id is matched against the server's own list, never used as a path."""
        name = Path(str(run_id)).name
        entry = next((e for e in self._undo_entries() if e.run_id == name), None)
        if entry is None:
            raise LookupError("That change wasn't found.")
        dismiss_undo_entry(entry.path)

    def run_undo_steps(self, steps: list[dict], *, confirmed: bool = False) -> list[UndoOutcome]:
        if not confirmed:
            raise PermissionError("Undo needs explicit confirmation.")
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("Another request is still running.")
        try:
            outcomes = run_undo(steps, self.policy)
            self.context.clear()                 # undone files must not stay "remembered"
            return outcomes
        finally:
            self._lock.release()

    # ----------------------------------------------------------- recovery
    def interrupted(self) -> tuple[list[RecoveryReport], list[str]]:
        """Call once at startup, before any request: earlier runs that never finished."""
        runs, errors = find_interrupted(self.journal_dir)
        reports = []
        for run in runs:
            try:
                reports.append(recovery_report(run, self.backup_dir))
            except (OSError, ValueError) as exc:
                errors.append(f"{run.path.name}: {exc}")
        return reports, errors

    def _find_interrupted(self, run_id):
        runs, _ = find_interrupted(self.journal_dir)
        name = Path(str(run_id)).name       # match only against the server's own list
        return next((r for r in runs if r.path.name == name), None)

    def dismiss_interrupted(self, run_id) -> None:
        run = self._find_interrupted(run_id)
        if run is None:
            raise LookupError("That interrupted run wasn't found.")
        acknowledge(run.path, "reviewed by the user")

    def undo_interrupted(self, run_id, *, confirmed: bool = False, expected=None) -> list[UndoOutcome]:
        """Undo what an interrupted run is known to have done. The steps come from the
        journal and the disk, never from the caller."""
        if not confirmed:
            raise PermissionError("Undo needs explicit confirmation.")
        run = self._find_interrupted(run_id)
        if run is None:
            raise LookupError("That interrupted run wasn't found.")
        steps = recovery_report(run, self.backup_dir).undo_steps
        if expected is not None and expected != revision(steps):
            raise RuntimeError("Recovery changed. Review the current steps.")
        return self._journaled_undo(run.path, steps)
