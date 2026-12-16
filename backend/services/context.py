from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable

from backend.security.pathutil import is_within, norm, same_path

CREATING = frozenset({"create_folder", "create_text_file", "copy_file"})
TOUCHING = frozenset({"edit_text_file", "open_file", "copy_path_to_clipboard"})


class SessionContext:
    """Short-term memory: which files the conversation touched, and the one file 'it' means.
    Only full paths are kept, never file contents. It is updated only from what really
    happened (the execution report), and the filesystem stays the source of truth: every
    remembered path is checked again by the security layer before it is used."""

    MAX_RECENT = 30
    MAX_FROM_RESULTS = 20

    def __init__(self, ttl_seconds: float = 1800.0, clock: Callable[[], float] = time.monotonic):
        self._lock = threading.Lock()
        self._clock, self._ttl = clock, ttl_seconds
        self._stamp = clock()
        self._recent: list[str] = []        # newest first, no duplicates
        self._results: tuple[str, ...] = ()
        self._subject: str | None = None

    # ------------------------------------------------------------------ reads
    def _fresh(self) -> None:               # lock held
        if self._clock() - self._stamp > self._ttl:
            self._recent, self._subject = [], None
            self._results = ()

    def results(self):
        with self._lock:
            self._fresh()
            return self._results

    def paths(self) -> list[str]:
        with self._lock:
            self._fresh()
            return list(self._recent)

    def subject(self) -> str | None:
        with self._lock:
            self._fresh()
            return self._subject

    def clear(self) -> None:
        with self._lock:
            self._recent, self._subject = [], None
            self._results = ()

    # ----------------------------------------------------------- internals
    def _touch(self, path: str) -> None:
        self._recent = [p for p in self._recent if not same_path(p, path)]
        self._recent.insert(0, path)
        del self._recent[self.MAX_RECENT:]

    def _forget(self, path: str) -> None:
        self._recent = [p for p in self._recent if not is_within(p, path)]
        if self._subject and is_within(self._subject, path):
            self._subject = None

    @staticmethod
    def _remap(path: str, src: str, dst: str) -> str | None:
        if same_path(path, src):
            return dst
        if is_within(path, src):
            try:
                return str(Path(dst) / Path(path).relative_to(src))
            except ValueError:
                return None
        return None

    def _move(self, src: str, dst: str) -> None:
        out: list[str] = []
        for p in self._recent:
            p = self._remap(p, src, dst) or p
            if not any(same_path(p, q) for q in out):
                out.append(p)
        self._recent = out
        self._touch(dst)
        if self._subject:
            self._subject = self._remap(self._subject, src, dst) or self._subject

    # ----------------------------------------------------------------- writes
    def note_report(self, report) -> None:
        """Learn from an ExecutionReport. Only steps that really happened count."""
        touched: list[str] = []
        single_read: str | None = None
        with self._lock:
            self._fresh()
            self._stamp = self._clock()
            self._results = ()
            for r in report.results:              # listings: remembered by name, not as "it"
                out = r.output or {}
                entries = out.get("entries") or []
                if (not report.outcomes and r.status == "success" and not out.get("truncated")
                        and entries and len(entries) == out.get("count")):
                    self._results = tuple(entry["path"] for entry in entries)
                else:
                    self._results = ()
                if r.status == "success" and "count" in out and not out.get("truncated"):
                    sample = list(out.get("sample", []))[: self.MAX_FROM_RESULTS]
                    for p in reversed(sample):
                        self._touch(p)
                    if out.get("count") == 1 and len(sample) == 1:
                        single_read = sample[0]
            for o in report.outcomes:
                if o.status != "done":
                    continue
                out = o.output or {}
                if o.action in CREATING or o.action in TOUCHING:
                    p = out.get("path")
                    if p:
                        self._touch(p)
                        touched.append(p)
                elif o.action in ("move_file", "rename_file"):
                    s, d = out.get("source"), out.get("destination")
                    if s and d:
                        self._move(s, d)
                        touched = [self._remap(t, s, d) or t for t in touched] + [d]
                elif o.action == "move_to_recycle_bin":
                    p = out.get("path")
                    if p:
                        self._forget(p)
                        touched = [t for t in touched if not is_within(t, p)]
            distinct: dict[str, str] = {}
            for t in touched:
                distinct.setdefault(norm(t), t)
            if len(distinct) == 1:
                self._subject = next(iter(distinct.values()))
            elif len(distinct) > 1:
                self._subject = None              # "it" would be ambiguous
            elif single_read:
                self._subject = single_read
