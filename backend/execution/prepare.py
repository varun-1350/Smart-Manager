from __future__ import annotations

import hashlib
import json
import os
import time
from backend.nlp.conditions import compile_condition
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from backend.tools.filesystem.common import identity, sha256_file
from backend.tools.filesystem import archives
from backend.planner.validator import validate_plan
from backend.resolution.models import (AmbiguousFolder, ClashCandidate, FolderChoice,
                                       NameClash)
from backend.schemas.plan import ExecutionPlan
from backend.schemas.task import Task
from backend.security.errors import SecurityError
from backend.security.pathutil import norm
from backend.security.paths import PathPolicy
from backend.security.preflight import preflight, action_rules
from backend.cancellation import checkpoint
from backend.tools.filesystem.scan import is_link
from backend.tools.filesystem.naming import free_name
from backend.tools.filesystem.textedit import count_replacements
from backend.tools.filesystem.scan import ScanResult

from .answers import AnswerError
from .reads import ReadSummary, run_read
from .selection import SelectionError, select

READ_ONLY = frozenset({"search_files", "list_files", "refine_results", "file_info",
                       "read_text_file"})
CREATORS = frozenset({"create_folder", "create_text_file"})
STATE_CHANGING = frozenset({"create_folder", "create_text_file", "move_file", "copy_file",
                            "create_zip", "extract_zip",
                            "rename_file", "edit_text_file", "move_to_recycle_bin"})
MAX_OPERATIONS = 200
SAMPLE = 20
MAX_CLASHES_SHOWN = 8                                                       # NEW


def _clip(text: str, n: int = 60) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= n else flat[: n - 3] + "..."


@dataclass(frozen=True)
class Operation:
    """One concrete thing the executor would do to one real path."""
    task_id: str
    action: str
    source: str | None
    destination: str | None
    detail: dict
    risk: str
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return asdict(self)

    def describe(self) -> str:
        a, s, d = self.action, self.source, self.destination
        if a == "open_file":
            return f"Open {s}"
        if a == "copy_path_to_clipboard":
            return f"Copy the path of {s} to the clipboard"
        if a == "move_to_recycle_bin":
            if self.detail.get("replaced_by"):                              # NEW
                return (f"Replace {s}: move the existing file to the Recycle Bin "
                        f"(restore it by hand if you change your mind)")
            return f"Move {s} to the Recycle Bin"
        if a == "copy_file":
            return f"Copy {s} -> {d}"
        if a == "create_zip":
            return f"Compress {s} -> {d} ({len(self.detail['members'])} entries, {self.detail['bytes']:,} bytes)"
        if a == "extract_zip":
            return f"Extract {self.detail['member']} from {s} -> {d} ({self.detail['bytes']:,} bytes)"
        if a == "move_file":
            return f"Move {s} -> {d}"
        if a == "rename_file":
            return f"Rename {s} -> {d}"
        if a == "edit_text_file":
            if self.detail.get("redacted"):
                return f"Edit text in {s}"
            if self.detail.get("operation") == "append":
                text = self.detail["text"]
                return f"Append {len(text)} characters to {s}: '{_clip(text)}'"
            n = self.detail.get("occurrences")
            where = f" ({n} place{'' if n == 1 else 's'})" if n else ""
            return (f"In {s}, replace '{_clip(self.detail['old_text'])}' "
                    f"with '{_clip(self.detail['new_text'])}'{where}")
        if a == "create_folder":
            return f"Create folder {d}"
        if a == "create_text_file":
            return f"Create text file {d}"
        return f"{a} {s or d}"


@dataclass
class Prepared:
    plan_id: str
    operations: list[Operation]
    reads: list[ReadSummary]
    problems: list[str]
    needs_approval: bool
    digest: str                     # "" when there are problems: nothing can be approved
    notes: list[str] = field(default_factory=list)              # how folder names were resolved
    choices: list[FolderChoice] = field(default_factory=list)   # questions only the user can answer
    clash: NameClash | None = None                              # NEW: name clashes awaiting a decision
    clash_pairs: list[tuple[str, str]] = field(default_factory=list)  # NEW

    @property
    def ok(self) -> bool:
        return not self.problems

    def summary(self) -> str:
        lines: list[str] = []
        for r in self.reads:
            if r.headline:
                lines.append(f"{r.task_id}: {r.headline}")
                lines += [f"    {s}" for s in r.lines]
                lines += [f"    {s}" for s in r.private]
                continue
            more = " (stopped early: too many matches)" if r.truncated else ""
            lines.append(f"{r.task_id}: found {r.count} item(s) in {r.scope}{more}")
            lines += [f"    {s}" for s in r.sample]
            if r.count > len(r.sample):
                lines.append(f"    ... and {r.count - len(r.sample)} more")
        lines += [f"Folder {n}" for n in self.notes]
        if self.operations:
            lines.append(f"Planned changes ({len(self.operations)}):")
            for o in self.operations:
                lines.append(f"  [{o.risk.upper()}] {o.describe()}")
                lines += [f"      note: {w}" for w in o.warnings]
        if self.problems:
            lines.append("Problems:")
            lines += [f"  - {p}" for p in self.problems]
        return "\n".join(lines)


def _plan_dict(plan: ExecutionPlan) -> dict:
    if hasattr(plan, "model_dump"):
        return plan.model_dump(mode="json")
    return json.loads(plan.json())


def compute_digest(plan: ExecutionPlan, operations: list[Operation]) -> str:
    payload = {"v": 1, "plan": _plan_dict(plan), "operations": [o.to_dict() for o in operations]}
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _items(task: Task) -> list:
    p = task.parameters
    if "targets" in p:
        return p["targets"]
    return [p["target"]] if "target" in p else []


def _fingerprint(path) -> dict:
    """Size and modified time, so an approval to replace a file only covers THAT version of it."""
    try:
        st = os.stat(path)
        return {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "identity": identity(path)}
    except OSError:
        return {}


def _operations(order, by_id, checks, created, decisions) -> list[Operation]:   # NEW arg
    ops: list[Operation] = []
    new_paths = {str(p) for p in created.values()}
    for tid in order:
        task, c = by_id[tid], checks[tid]
        if task.action in READ_ONLY:
            continue
        p, risk = task.parameters, task.risk_level.value
        warns = tuple(w for w in c.warnings if w not in c.conflicts)

        def add(source, destination=None, detail=None, risk_level=None, action=None):
            detail = dict(detail or {})
            if source and (action or task.action) in STATE_CHANGING and source not in new_paths:
                detail["fingerprint"] = _fingerprint(source)
                if task.action == "edit_text_file" and detail["fingerprint"]:
                    try:
                        detail["expected_hash"] = sha256_file(source)
                    except OSError:
                        detail["expected_hash"] = None
            ops.append(Operation(tid, action or task.action, source, destination, detail,
                                 risk_level or risk, warns))

        if task.action in CREATORS:
            add(None, c.paths[0])
            continue
        sources = list(c.paths)
        for item in _items(task):
            if "from_task" in item and item["select"] == "created":
                sources.append(str(created[item["from_task"]]))   # exists only after its task runs
        for src in sources:
            if task.action in ("move_file", "copy_file"):
                target = Path(c.destination) / Path(src).name
                mode = decisions.get((src, str(target)))                              # NEW
                if mode == "skip":
                    continue                   
                elif mode == "replace":
                    add(str(target), None, {"replaced_by": src, "existing": _fingerprint(target)},
                        "destructive",
                        "move_to_recycle_bin")                    # the old file goes to the bin first
                elif mode == "keep_both":
                    target = Path(c.destination) / free_name(c.destination, Path(src).name)
                add(src, str(target))
            elif task.action in ("create_zip", "extract_zip"):
                add(src, detail={"output": p["output"]})
            elif task.action == "rename_file":
                add(src, str(Path(src).parent / p["new_name"]))
            elif task.action == "edit_text_file":
                detail = {k: p[k] for k in ("operation", "text", "old_text", "new_text") if k in p}
                if detail.get("operation") == "replace":
                    n = count_replacements(src, detail["old_text"])
                    if n is not None:
                        detail["occurrences"] = n
                add(src, None, detail)
            else:
                add(src)
    return ops


def _expand_copies(operations, policy):
    """Preview every item separately so interrupted copies have journaled undo steps."""
    expanded = []

    def visit(op, src, dst):
        checkpoint()
        if len(expanded) >= MAX_OPERATIONS:
            raise SecurityError(f"Folder copy exceeds the {MAX_OPERATIONS} item limit.")
        if is_link(os.lstat(src)):
            raise SecurityError(f"Cannot copy links or junctions: {src}")
        src = policy.check(src, mutating=False, must_exist=True)
        dst = policy.check(dst, mutating=True)
        if os.path.lexists(dst):
            raise SecurityError(f"'{dst}' already exists. Choose another destination.")
        problems = action_rules(policy, "copy_file", src)
        if problems:
            raise SecurityError(problems[0])
        if src.is_file():
            expanded.append(replace(op, source=str(src), destination=str(dst),
                                    detail={"fingerprint": _fingerprint(src)}))
            return
        expanded.append(replace(op, action="create_folder", source=None,
                                destination=str(dst), detail={"copied_folder": str(src)}))
        children = []
        with os.scandir(src) as entries:
            for entry in entries:
                checkpoint()
                if len(children) + len(expanded) >= MAX_OPERATIONS:
                    raise SecurityError(f"Folder copy exceeds the {MAX_OPERATIONS} item limit.")
                children.append(entry.name)
        for name in sorted(children, key=str.casefold):
            visit(op, src / name, dst / name)

    for op in operations:
        if op.action in ("create_zip", "extract_zip"):
            expanded.extend(archives.preview(op, policy))
        elif op.action == "copy_file" and Path(op.source).is_dir():
            visit(op, Path(op.source), Path(op.destination))
        else:
            expanded.append(op)
    return expanded


def _collisions(ops: list[Operation]) -> list[str]:
    out: list[str] = []
    touched: dict[str, list[Operation]] = {}
    for o in ops:
        if o.action in STATE_CHANGING and o.source and o.action != "extract_zip":
            touched.setdefault(norm(o.source), []).append(o)
    for group in touched.values():
        if len(group) > 1 and any(g.action != "edit_text_file" for g in group):
            ids = ", ".join(g.task_id for g in group)
            out.append(f"'{group[0].source}' would be changed by more than one step ({ids}).")
    produced: dict[str, Operation] = {}
    for o in ops:
        if o.destination and o.action in STATE_CHANGING:
            key = norm(o.destination)
            if key in produced:
                out.append(f"'{o.destination}' would be produced by more than one step "
                           f"({produced[key].task_id}, {o.task_id}).")
            produced[key] = o
    return out


def _describe_clashes(pairs: list[tuple[str, str]]) -> NameClash:                  # NEW
    shown = []
    for src, existing in pairs[:MAX_CLASHES_SHOWN]:
        def info(p):
            try:
                st = os.stat(p)
                return st.st_size, st.st_mtime
            except OSError:
                return None, 0.0
        e_size, e_mod = info(existing)
        s_size, s_mod = info(src)
        shown.append(ClashCandidate(
            src, existing, os.path.isdir(existing), e_size, e_mod, s_size, s_mod,
            free_name(Path(existing).parent, Path(existing).name)))
    n = len(pairs)
    word = "name is" if n == 1 else "names are"
    return NameClash(n, tuple(shown), len(shown),
                     f"{n} {word} already used in the destination. Choose what to do.")


def prepare(plan: ExecutionPlan, policy: PathPolicy) -> Prepared:
    """Phase 1. Runs only read-only tasks (search, list, count, read...). Resolves references
    to real files, applies the security rules to every one, and returns the exact operations
    plus a digest. Changes nothing on disk. Raises PlanningError if the plan itself is malformed."""
    order = validate_plan(plan)
    policy = policy.scoped()               # notes and a lookup cache for THIS preparation only
    by_id = {t.task_id: t for t in plan.tasks}
    choices: list[FolderChoice] = []
    problems: list[str] = []
    failed: set[str] = set()
    scans: dict[str, ScanResult] = {}
    scan_meta: dict[str, tuple[str, bool]] = {}
    reads: list[ReadSummary] = []
    concrete: dict[str, list[Path]] = {}      # task_id -> real files its reference resolved to
    chosen: dict[str, set[str]] = {}          # task_id -> normalized paths it picked
    created: dict[str, Path] = {}             # task_id -> path a create task will make
    planned: dict[str, Path] = {}
    changed = False                           # has an earlier task already changed things?

    for tid in order:
        task = by_id[tid]
        label = f"{tid} ({task.action})"
        broken = next((d for d in task.dependencies if d in failed), None)
        if broken:
            problems.append(f"{label}: can't go ahead because {broken} has a problem.")
            failed.add(tid)
            continue
        try:
            if task.action in READ_ONLY:
                if changed:
                    raise SecurityError("A read that comes after a change can't be previewed "
                                        "yet. Please make these separate requests.")
                reads.append(run_read(task, policy, planned, scans, scan_meta))
            elif task.action in CREATORS:
                path = policy.resolve_new(task.parameters, planned)
                created[tid] = path
                if task.action == "create_folder":
                    planned[norm(path)] = path
                changed = True
            else:
                for item in _items(task):
                    if "from_task" not in item or item["select"] == "created":
                        continue
                    result = scans[item["from_task"]]
                    excluded: set[str] = set()
                    for other in item.get("except_tasks", []):
                        if other not in chosen:
                            raise SelectionError("'The rest' can only leave out files picked "
                                                 "from the same search.")
                        excluded |= chosen[other]
                    picked = select(result.items, result.truncated, item["select"], excluded)
                    concrete[tid] = [Path(i.path) for i in picked]
                    chosen[tid] = {norm(i.path) for i in picked}
                changed = changed or task.action in STATE_CHANGING
        except (SecurityError, SelectionError, AnswerError) as exc:
            problems.append(f"{label}: {exc}")
            if isinstance(exc, AmbiguousFolder):
                choices.append(exc.choice)
            failed.add(tid)

    # Second pass: the full security rules, now with real files instead of references.
    report = preflight(plan, policy, concrete=concrete)
    checks = {c.task_id: c for c in report.tasks}
    clash_pairs: list[tuple[str, str]] = []                                         # NEW
    clash_msgs: set[str] = set()                                                    # NEW
    for c in report.tasks:
        problems += [f"{c.task_id} ({c.action}): {m}" for m in c.problems]
        problems += [f"{c.task_id} ({c.action}): {m}" for m in c.conflicts]
        clash_pairs += c.clash_items
        clash_msgs |= {f"{c.task_id} ({c.action}): {m}" for m in c.conflicts}
        choices += c.choices
    problems = list(dict.fromkeys(problems))

    # A clash is a question for the user, not a dead end, but only when nothing ELSE is wrong.
    only_clashes = bool(clash_pairs) and all(p in clash_msgs for p in problems) and not choices
    operations: list[Operation] = []
    if not problems:
        operations = _operations(order, by_id, checks, created, policy.clash_decisions)
        try:
            operations = _expand_copies(operations, policy)
        except InterruptedError:
            raise
        except (SecurityError, OSError) as exc:
            problems.append(f"Stopped before making changes. {exc}")
            operations = []
        keepers = {path: pair for read in reads for path, pair in read.keepers.items()}
        for index, op in enumerate(operations):
            bounds = by_id[op.task_id].parameters.get("size_condition")
            if bounds is not None:
                size = op.detail.get("fingerprint", {}).get("size")
                condition = by_id[op.task_id].parameters.get("condition")
                if (op.action != by_id[op.task_id].action or size is None or not Path(op.source).is_file()
                        or (bounds["minimum"] is not None and size < bounds["minimum"])
                        or (bounds["maximum"] is not None and size > bounds["maximum"])):
                    problems.append("The file does not meet the requested size condition.")
                elif condition and not compile_condition(condition)(Path(op.source).name, os.stat(op.source), time.time()):
                    problems.append("The file does not meet the requested condition.")
                else:
                    operations[index] = replace(op, warnings=(*op.warnings, f"Size condition met at {size:,} bytes"))
            if op.source in keepers:
                keeper, digest = keepers[op.source]
                operations[index] = replace(op, detail={**op.detail, "keeper": keeper, "duplicate_hash": digest},
                                            warnings=(*op.warnings, f"Identical copy kept at {keeper}"))
            if op.detail.get("fingerprint") == {} or ("expected_hash" in op.detail and not op.detail["expected_hash"]):
                problems.append("Cannot verify the source. Check permissions and retry.")
        problems += _collisions(operations)
        if len(operations) > MAX_OPERATIONS:
            problems.append(f"Too many operations ({len(operations)}). The limit is "
                            f"{MAX_OPERATIONS}. Please narrow the request.")
    if problems:
        operations = []
    digest = "" if problems else compute_digest(plan, operations)
    unique = list({c.key: c for c in choices}.values())      # one question per name
    clash = _describe_clashes(clash_pairs) if only_clashes else None
    return Prepared(plan.plan_id, operations, reads, problems,
                    any(t.approval_required for t in plan.tasks), digest,
                    notes=list(dict.fromkeys(policy.trace or [])), choices=unique,
                    clash=clash, clash_pairs=clash_pairs if only_clashes else [])
