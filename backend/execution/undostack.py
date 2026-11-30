from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .file_journal import JournalRun, read_journal
from .recovery import recovery_report

MAX_ENTRIES = 10          # how many changes can be undone, newest first
MAX_AGE_DAYS = 30         # older changes drop off the list
MAX_SCAN = 200            # never read more journal files than this
SKIP_FINISH = frozenset({"interrupted_reviewed"})   # handled by the recovery banner instead


@dataclass
class UndoEntry:
    path: Path
    started_at: str
    title: str
    steps: list[dict]     # what is still to undo, newest step first
    total: int            # how many undoable steps the run had

    @property
    def run_id(self) -> str:
        return self.path.name

    @property
    def partial(self) -> bool:
        return len(self.steps) < self.total


def _key(step: dict) -> str:
    return json.dumps(step, sort_keys=True, default=str)


def _resolved(run: JournalRun) -> set[str]:
    """Undo steps that were already dealt with: undone, or handed to the user (Recycle Bin)."""
    done: set[str] = set()
    for event in run.undo_events:
        for result in event.get("results", []):
            if result.get("status") in ("undone", "manual") and isinstance(result.get("step"), dict):
                done.add(_key(result["step"]))
    return done


def _started(run: JournalRun, path: Path) -> float:
    try:
        return datetime.fromisoformat(run.started_at).timestamp()
    except (ValueError, TypeError):
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0


def _title(descriptions: list[str]) -> str:
    if not descriptions:
        return "An earlier change"
    first = " ".join(descriptions[0].split())
    first = first if len(first) <= 120 else first[:117] + "..."
    more = len(descriptions) - 1
    return first if more == 0 else f"{first} (and {more} more)"


def undo_stack(journal_dir, backup_dir, *, limit: int = MAX_ENTRIES,
               max_age_days: int = MAX_AGE_DAYS, now: float | None = None) -> list[UndoEntry]:
    """Changes that can still be undone, newest first, rebuilt from the safety journals.
    Runs that never finished are left to the recovery banner, not listed here."""
    folder = Path(journal_dir)
    if not folder.is_dir():
        return []
    now = time.time() if now is None else now
    cutoff = now - max_age_days * 86400
    try:
        paths = sorted(folder.glob("*.jsonl"), key=lambda p: p.name, reverse=True)[:MAX_SCAN]
    except OSError:
        return []
    found: list[tuple[float, str, UndoEntry]] = []
    for path in paths:
        try:
            run = read_journal(path)
        except (OSError, ValueError):
            continue
        if run.interrupted or run.dismissed or run.finish_status in SKIP_FINISH:
            continue
        started = _started(run, path)
        if started < cutoff:
            continue
        completed = recovery_report(run, backup_dir).completed       # steps that really happened
        if not completed:
            continue
        resolved = _resolved(run)
        every = [c["undo"] for c in reversed(completed)]             # newest step first
        remaining = [s for s in every if _key(s) not in resolved]
        if not remaining:
            continue
        entry = UndoEntry(path, run.started_at, _title([c["description"] for c in completed]),
                          remaining, len(every))
        found.append((started, path.name, entry))
    found.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [entry for _, _, entry in found[:limit]]