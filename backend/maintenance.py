from __future__ import annotations

import hashlib
import os
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path

from backend.execution.file_journal import list_runs
from backend.execution.undostack import MAX_AGE_DAYS, undo_stack
from backend.security.pathutil import is_link, norm

MIN_DAYS, MAX_DAYS = 7, 3650
AUTO_DAYS = 90
DAY = 86400.0


@dataclass(frozen=True)
class Item:
    path: str
    kind: str            # "journal" | "backup"
    size: int
    mtime_ns: int
    identity: int = 0        # re-checked just before deleting: a file that changed is left alone


@dataclass
class CleanupPlan:
    days: int
    items: list[Item]
    unreadable: int = 0  # journals that couldn't be read: never deleted
    protected: int = 0   # old enough to delete but still needed (interrupted run, current undo)

    @property
    def revision(self):
        records = sorted((i.kind, i.path, i.size, i.mtime_ns, i.identity) for i in self.items)
        return hashlib.sha256(repr((self.days, records)).encode()).hexdigest()

    def summary(self) -> dict:
        return {"journals": sum(1 for i in self.items if i.kind == "journal"),
                "backups": sum(1 for i in self.items if i.kind == "backup"),
                "bytes": sum(i.size for i in self.items),
                "kept_needed": self.protected, "unreadable": self.unreadable}


@dataclass
class CleanupResult:
    deleted: int = 0
    freed_bytes: int = 0
    skipped: int = 0                              # changed or vanished since the preview
    failed: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"deleted": self.deleted, "freed_bytes": self.freed_bytes,
                "skipped": self.skipped, "failed": list(self.failed)}


def _check_days(days) -> None:
    if type(days) is not int or not MIN_DAYS <= days <= MAX_DAYS:
        raise ValueError(f"The number of days must be a whole number from {MIN_DAYS} to {MAX_DAYS}.")


def _regular_files(directory, suffix: str) -> list[tuple[Path, os.stat_result]]:
    """Plain files directly inside `directory` (no sub-folders, no links)."""
    out: list[tuple[Path, os.stat_result]] = []
    try:
        with os.scandir(directory) as it:
            for entry in it:
                if not entry.name.lower().endswith(suffix):
                    continue
                try:
                    st = os.lstat(entry.path)
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode) and not is_link(st):
                    out.append((Path(entry.path), st))
    except OSError:
        pass
    return sorted(out, key=lambda pair: pair[0].name)


def _needed_backup_names(runs, extra_steps) -> set[str]:
    """Edit backups that recovery or the current undo could still use (lower-case names)."""
    names: set[str] = set()
    for run in runs:
        if not run.interrupted:
            continue
        for step in run.steps.values():
            op = step.op or {}
            if op.get("action") == "edit_text_file" and step.before_sha256 and op.get("source"):
                names.add(f"{step.before_sha256[:16]}-{Path(str(op['source'])).name}.bak".lower())
    for step in extra_steps:
        backup = step.get("backup") if isinstance(step, dict) else None
        if backup:
            names.add(Path(str(backup)).name.lower())
    return names


def usage(journal_dir, backup_dir, db_path) -> dict:
    journals = _regular_files(journal_dir, ".jsonl")
    backups = _regular_files(backup_dir, ".bak")
    database = 0
    if db_path:
        for suffix in ("", "-wal", "-shm"):
            try:
                database += os.stat(str(db_path) + suffix).st_size
            except OSError:
                pass
    return {"journals": len(journals), "journal_bytes": sum(st.st_size for _, st in journals),
            "backups": len(backups), "backup_bytes": sum(st.st_size for _, st in backups),
            "database_bytes": database}


def plan_cleanup(journal_dir, backup_dir, days, *, now=None, keep_journals=(),
                 extra_undo_steps=()) -> CleanupPlan:
    """What would be deleted. Never changes anything."""
    _check_days(days)
    now = time.time() if now is None else now
    cutoff = now - days * DAY
    runs, errors = list_runs(journal_dir)
    by_name = {r.path.name.lower(): r for r in runs}
    keep = {str(n).lower() for n in keep_journals}
    needed = _needed_backup_names(runs, extra_undo_steps)
    # The visible ten entries can change after an undo or dismissal.
    retained = undo_stack(journal_dir, backup_dir, limit=len(runs), max_age_days=MAX_AGE_DAYS, now=now, runs=runs)
    keep.update(e.run_id.lower() for e in retained)
    needed.update(_needed_backup_names([], (step for e in retained for step in e.steps)))
    items: list[Item] = []
    protected = 0
    for path, st in _regular_files(journal_dir, ".jsonl"):
        if st.st_mtime >= cutoff:
            continue
        name = path.name.lower()
        run = by_name.get(name)
        if run is None:
            continue                                  # unreadable: counted, never deleted
        if run.interrupted or run.damaged or name in keep:
            protected += 1
            continue
        items.append(Item(str(path), "journal", st.st_size, st.st_mtime_ns, st.st_ino))
    incomplete = bool(errors) or any(r.damaged for r in runs)
    for path, st in _regular_files(backup_dir, ".bak"):
        if st.st_mtime >= cutoff:
            continue
        if incomplete or path.name.lower() in needed:
            protected += 1
            continue
        items.append(Item(str(path), "backup", st.st_size, st.st_mtime_ns, st.st_ino))
    return CleanupPlan(days, items, unreadable=len(errors), protected=protected)


def apply_cleanup(plan: CleanupPlan, journal_dir, backup_dir) -> CleanupResult:
    """Delete what the plan lists, re-checking each file first."""
    roots = {"journal": norm(journal_dir), "backup": norm(backup_dir)}
    result = CleanupResult()
    for item in plan.items:
        path = Path(item.path)
        try:
            if norm(path.parent) != roots.get(item.kind):
                result.failed.append(f"{path.name}: not in the expected folder")
                continue
            st = os.lstat(path)
            if (is_link(st) or not stat.S_ISREG(st.st_mode)
                    or st.st_ino != item.identity or st.st_size != item.size
                    or st.st_mtime_ns != item.mtime_ns):
                result.skipped += 1                   # it changed since the preview
                continue
            os.remove(path)
            result.deleted += 1
            result.freed_bytes += st.st_size
        except FileNotFoundError:
            result.skipped += 1
        except OSError as exc:
            result.failed.append(f"{path.name}: {exc}")
    return result


def preview(journal_dir, backup_dir, db_path, days, **keep) -> dict:
    plan = plan_cleanup(journal_dir, backup_dir, days, **keep)
    return {"days": days, "usage": usage(journal_dir, backup_dir, db_path),
            "revision": plan.revision, "cleanup": plan.summary()}


def run(journal_dir, backup_dir, days, *, revision=None, **keep) -> dict:
    plan = plan_cleanup(journal_dir, backup_dir, days, **keep)
    if revision is not None and plan.revision != revision:
        raise RuntimeError("Cleanup changed. Review the new storage preview.")
    return apply_cleanup(plan, journal_dir, backup_dir).to_dict()


def auto_cleanup(settings, journal_dir, backup_dir, *, now=None) -> CleanupResult | None:
    """Start-up tidy-up. Never raises: housekeeping must not stop the app from starting."""
    try:
        if not settings.get("auto_cleanup"):
            return None
        plan = plan_cleanup(journal_dir, backup_dir, AUTO_DAYS, now=now)
        if not plan.items:
            return None
        return apply_cleanup(plan, journal_dir, backup_dir)
    except Exception:
        return None
