from __future__ import annotations

import json
from functools import lru_cache
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from backend.tools.filesystem.common import identity, sha256_file

from .prepare import Operation
from .report import OperationOutcome


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")   # keeps same-second runs in order


def append_event(path, record: dict) -> None:
    """Append one JSON line and force it to disk before returning."""
    line = json.dumps({**record, "ts": _now()}, ensure_ascii=True,
                      separators=(",", ":"), default=str) + "\n"
    needs_newline = False
    try:                                  # a crash can leave a half-written last line
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            if fh.tell() > 0:
                fh.seek(-1, os.SEEK_END)
                needs_newline = fh.read(1) != b"\n"
    except FileNotFoundError:
        pass
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(("\n" if needs_newline else "") + line)
        fh.flush()
        os.fsync(fh.fileno())


def journal_operation(op):
    data = op.to_dict()
    data["detail"] = {k: v for k, v in op.detail.items()
                      if k in {"operation", "fingerprint", "occurrences", "replaced_by"}}
    if op.action == "edit_text_file":
        data["detail"]["redacted"] = True
    return data


class FileJournal:
    """One JSON-lines file per execution. The 'before' line reaches the disk BEFORE the
    change happens, so after a crash we know exactly which step was in flight."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.path: Path | None = None

    def _write(self, record: dict) -> None:
        if self.path is None:
            raise OSError("The journal hasn't been started.")
        append_event(self.path, record)

    def start(self, plan_id, digest, operations: list[Operation]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        safe = re.sub(r"[^A-Za-z0-9_-]", "", str(plan_id))[:40] or "plan"
        for n in range(100):
            candidate = self.directory / f"{stamp}-{safe}{'' if n == 0 else f'-{n}'}.jsonl"
            try:
                with open(candidate, "x", encoding="utf-8"):     # never reuse a file
                    pass
            except FileExistsError:
                continue
            self.path = candidate
            break
        else:
            raise OSError("Couldn't create a journal file.")
        self._write({"event": "start", "plan_id": plan_id, "digest": digest,
                     "operations": [journal_operation(o) for o in operations]})

    def before(self, index: int, op: Operation) -> None:
        record = {"event": "before", "index": index, "op": journal_operation(op)}
        if op.action in ("move_file", "rename_file") and op.source:
            record["op"]["detail"]["identity"] = identity(op.source)
        if op.action == "edit_text_file" and op.source:
            record["before_sha256"] = sha256_file(op.source)   # lets recovery tell if it ran
        self._write(record)

    def after(self, index: int, op: Operation, outcome: OperationOutcome) -> None:
        undo = dict(outcome.undo) if outcome.undo else None
        if undo:
            undo["step_index"] = index
            if undo.get("op") in {"remove_empty_folder", "remove_empty_file", "move_back"} and "identity" not in undo:
                undo["identity"] = identity(undo.get("from") or undo["path"])
        self._write({"event": "after", "index": index, "status": outcome.status,
                     "message": outcome.message, "undo": undo,
                     "partial": outcome.partial, "verified": outcome.verified,
                     "output": outcome.output})

    def finish(self, status: str) -> None:
        self._write({"event": "finish", "status": status})


# ------------------------------------------------------------------- reading
@dataclass
class Step:
    index: int
    op: dict
    before_sha256: str | None = None
    outcome: dict | None = None          # None = it started but we never saw it end


@dataclass
class JournalRun:
    path: Path
    plan_id: str
    digest: str
    started_at: str
    operations: list[dict]
    steps: dict[int, Step] = field(default_factory=dict)
    finish_status: str | None = None
    undo_events: list[dict] = field(default_factory=list)
    undo_pending: bool = False
    damaged: bool = False                # a line in the middle couldn't be read
    dismissed: bool = False              # the user chose to stop offering to undo this run

    @property
    def interrupted(self) -> bool:
        return self.finish_status is None or self.undo_pending

    def unknown_steps(self) -> list[Step]:
        return [s for _, s in sorted(self.steps.items()) if s.outcome is None]


def _validate_record(data):
    if not isinstance(data, dict):
        raise ValueError("invalid journal data")
    for key in ("source", "destination", "from", "to", "backup", "path", "action", "op"):
        value = data.get(key)
        if value is not None and (not isinstance(value, str) or "\x00" in value):
            raise ValueError(f"invalid journal {key}")
    for key in ("before_sha256", "expected_sha256", "backup_sha256"):
        if key in data and (not isinstance(data[key], str) or not re.fullmatch("[0-9a-f]{64}", data[key])):
            raise ValueError("invalid journal checksum")
    if "original_identity" in data:
        _validate_record({"identity": data["original_identity"]})
    if "identity" in data and (not isinstance(data["identity"], list)
                               or len(data["identity"]) != 2
                               or any(type(x) is not int for x in data["identity"])):
        raise ValueError("invalid file identity")
    if not isinstance(data.get("detail", {}), dict):
        raise ValueError("invalid operation details")


def read_journal(path) -> JournalRun:
    path = Path(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    records, damaged = [], False
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
            if not isinstance(rec, dict):
                raise ValueError("not an object")
        except (ValueError, RecursionError):
            if i != len(lines) - 1:      # a torn LAST line is a normal crash; others are damage
                damaged = True
            continue
        records.append(rec)
    if not records or records[0].get("event") != "start":
        raise ValueError("it has no start record")
    first = records[0]
    if not isinstance(first.get("operations", []), list):
        raise ValueError("invalid journal operation list")
    for op in first.get("operations", []):
        _validate_record(op)
    run = JournalRun(path, str(first.get("plan_id", "")), str(first.get("digest", "")),
                     str(first.get("ts", "")), list(first.get("operations", [])), damaged=damaged)
    for rec in records[1:]:
        event, idx = rec.get("event"), rec.get("index")
        if event in {"before", "after"} and (type(idx) is not int or idx < 0):
            raise ValueError("invalid journal step index")
        if event == "before":
            if not isinstance(rec.get("op"), dict):
                raise ValueError("invalid journal operation")
            _validate_record(rec["op"])
            if "before_sha256" in rec:
                _validate_record({"before_sha256": rec["before_sha256"]})
            run.steps[idx] = Step(idx, rec.get("op") or {}, rec.get("before_sha256"))
        elif event == "after":
            if rec.get("status") not in ("done", "unchanged", "failed", "skipped"):
                raise ValueError("invalid operation status")
            if rec.get("undo") is not None and not isinstance(rec["undo"], dict):
                raise ValueError("invalid undo step")
            if rec.get("undo"):
                undo = rec["undo"]
                _validate_record(undo)
                required = {"remove_empty_file": ("path",), "remove_empty_folder": ("path",),
                            "remove_copy": ("path", "source", "identity", "sha256"),
                            "remove_generated": ("path", "identity", "sha256"),
                            "move_back": ("from", "to"), "restore_from_recycle_bin": ("path",),
                            "restore_backup": ("path", "backup", "expected_sha256")}
                if undo.get("op") not in required or not all(undo.get(k) for k in required[undo["op"]]):
                    raise ValueError("incomplete undo step")
            run.steps.setdefault(idx, Step(idx, {})).outcome = rec
        elif event == "finish":
            if not isinstance(rec.get("status"), str):
                raise ValueError("invalid finish status")
            run.finish_status = rec["status"]
            run.undo_pending = False
        elif event == "undo_started":
            run.undo_pending = True
        elif event == "undo":
            results = rec.get("results", [])
            if not isinstance(results, list) or any(not isinstance(r, dict) for r in results):
                raise ValueError("invalid undo results")
            for result in results:
                _validate_record(result.get("step"))
                if result.get("restored_identity") is not None:
                    _validate_record({"identity": result["restored_identity"]})
                if result.get("status") not in ("undone", "manual", "failed"):
                    raise ValueError("invalid undo outcome")
            run.undo_pending = False
            run.undo_events.append(rec)
        elif event == "undo_dismissed":
            run.dismissed = True
    return run


@lru_cache(maxsize=4096)
def _indexed(path, stamp, size, generation):
    # Rebuildable, bounded index. Never retain legacy literal edit payloads.
    run = read_journal(path)
    for op in run.operations + [s.op for s in run.steps.values()]:
        if op.get("action") == "edit_text_file":
            op["detail"] = {"redacted": True}
    return run


def list_runs(directory) -> tuple[list[JournalRun], list[str]]:
    """Reuse recent journal parses. Keep large reports out of the cache."""
    runs, errors = [], []
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if not entry.name.lower().endswith(".jsonl"):
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                    if not entry.is_file(follow_symlinks=False):
                        raise ValueError("expected a regular journal")
                    path = Path(entry.path)
                    if st.st_size <= 4096:
                        # DirEntry.inode() opens every file on Windows. Creation
                        # time is already available from the directory enumeration.
                        generation = getattr(st, "st_birthtime_ns", st.st_ino)
                        run = _indexed(path, st.st_mtime_ns, st.st_size, generation)
                    else:
                        run = read_journal(path)
                    runs.append(run)
                except (OSError, ValueError) as exc:
                    errors.append(f"{entry.name}: {exc}")
    except FileNotFoundError:
        pass
    except OSError as exc:
        errors.append(f"Cannot list journals: {exc}")
    return sorted(runs, key=lambda run: run.path.name), errors


def find_interrupted(directory, exclude=None) -> tuple[list[JournalRun], list[str]]:
    runs, errors = list_runs(directory)
    skip = Path(exclude) if exclude else None
    return [r for r in runs if r.interrupted and r.path != skip], errors


def acknowledge(path, note: str = "reviewed") -> None:
    """The user has seen an interrupted run. It stops being listed as interrupted."""
    append_event(path, {"event": "finish", "status": "interrupted_reviewed", "note": note})


def record_undo(path, outcomes) -> None:
    append_event(path, {"event": "undo", "results": [
        {"step": o.step, "status": o.status, "message": o.message,
         "restored_identity": o.restored_identity} for o in outcomes]})

def dismiss_undo_entry(path) -> None:
    """Stop offering to undo this run. The files are left alone."""
    append_event(path, {"event": "undo_dismissed"})
