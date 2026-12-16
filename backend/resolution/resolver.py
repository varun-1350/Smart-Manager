from __future__ import annotations

import copy
import os
import time
from pathlib import Path
from typing import Callable

from backend.security.errors import SecurityError
from backend.security.pathutil import check_plain_name, is_within, same_path

from .finder import SearchState, find_exact, fuzzy_matches
from .models import AmbiguousFolder, Candidate, FolderChoice, name_key

MAX_SHOWN = 8
COUNT_CAP = 500


class FolderResolver:
    """Turns a bare folder name into one real folder, or asks. It only finds and validates
    folders: it never changes anything and knows nothing about tasks. `policy` supplies the
    security checks, which every candidate must pass."""

    def __init__(self, policy, memory, workspace, *, clock: Callable[[], float] = time.monotonic,
                 is_drive: Callable[[Path], bool] | None = None, workspace_depth: int = 3,
                 registered_depth: int = 2, drive_depth: int = 3, max_dirs: int = 20_000,
                 max_seconds: float = 3.0):
        self.policy, self.memory, self.workspace, self.clock = policy, memory, workspace, clock
        self.is_drive = is_drive or (lambda r: r.parent == r)
        self.workspace_depth, self.registered_depth = workspace_depth, registered_depth
        self.drive_depth, self.max_dirs, self.max_seconds = drive_depth, max_dirs, max_seconds
        self.last_scanned = 0                          # diagnostic only
        self.deep = False
        self.can_search_deeper = False

    def for_request(self, deep=False):
        lookup = copy.copy(self)
        lookup.deep = deep
        lookup.can_search_deeper = False
        if deep:
            lookup.workspace_depth = lookup.registered_depth = lookup.drive_depth = 32
            lookup.max_dirs = 80_000
            lookup.max_seconds = 15.0
        return lookup

    # ------------------------------------------------------------------ public
    def resolve(self, name: str, *, choices=None, trace=None, cache=None) -> Path:
        """Returns the folder, or raises AmbiguousFolder (the user must pick) or
        SecurityError (not found / not allowed)."""
        key = name_key(check_plain_name(name, "folder name"))
        if not key:
            raise SecurityError(f"'{name}' isn't a usable folder name.")
        if cache is not None and key in cache:
            kind, value = cache[key]
            if kind == "err":
                raise value
            return value
        try:
            path = self._resolve(name, key, choices or {}, trace)
        except SecurityError as exc:
            if cache is not None:
                cache[key] = ("err", exc)
            raise
        if cache is not None:
            cache[key] = ("ok", path)
        return path

    # --------------------------------------------------------------- internals
    def _resolve(self, name, key, choices, trace) -> Path:
        if key in choices:                              # the user already picked, for this request
            path = self._valid(Path(choices[key]))
            if path is None:
                raise SecurityError(f"The folder you picked for '{name}' is no longer available.")
            self._note(trace, name, path, "the folder you picked")
            return path

        ws = self._workspace()
        state = SearchState(self.max_dirs, self.clock() + self.max_seconds, self.clock)
        remembered = self._remembered(key)
        denied: list[Path] = []
        try:
            for tier, roots, depth in self._tiers(ws):
                usable = []
                for p in find_exact(state, roots, key, depth, self.policy.is_protected):
                    det = self._inspect(p)
                    (denied if det is None else usable).append(p if det is None else (p, det))
                if not usable:
                    continue
                if len(usable) == 1:
                    path, det = usable[0]
                    where = self._where(path, ws)
                    if state.incomplete:                # can't promise it is the only one
                        self.can_search_deeper = not self.deep
                        raise self._ask(name, key, "uncertain",
                                        [self._cand(path, det, where, "exact", 1.0)], limited=True)
                    self._note(trace, name, path, where)
                    return path
                if remembered is not None and any(same_path(remembered, p) for p, _ in usable):
                    self._note(trace, name, remembered, "your earlier choice")
                    self._touch(key)
                    return remembered
                raise self._ask(name, key, "conflict",
                                [self._cand(p, d, self._where(p, ws), "exact", 1.0)
                                 for p, d in usable])
            if denied:
                raise SecurityError(f"A folder called '{name}' exists ({denied[0]}), but I "
                                    "can't open it (permission denied).")
            if remembered is not None:                  # e.g. a typo you resolved before
                self._note(trace, name, remembered, "your earlier choice")
                self._touch(key)
                return remembered
            self.can_search_deeper = not self.deep
            close = []
            for score, path in fuzzy_matches(state, key):
                det = self._inspect(path)
                if det is not None:
                    close.append(self._cand(path, det, self._where(path, ws), "close", score))
            if close:
                raise self._ask(name, key, "uncertain", close)
            hint = (" The search was limited, so it may be deeper than I looked. Give the "
                    "full path, or set your workspace." if state.incomplete
                    else " Check the spelling, or give the full path.")
            if self.deep:
                hint = (" The deeper search was incomplete. Try a full path or a narrower workspace."
                        if state.incomplete else " Check the spelling or try a full path.")
            raise SecurityError(f"I can't find a folder called '{name}' in your workspace or "
                                f"allowed folders.{hint}")
        finally:
            self.last_scanned = state.visited

    def _tiers(self, ws):
        if ws is not None:
            yield "workspace", [ws], self.workspace_depth
        roots = self.policy.roots
        folders = [r for r in roots if not self.is_drive(r)]
        drives = [r for r in roots if self.is_drive(r)]
        if folders:
            yield "registered", folders, self.registered_depth
        if drives:
            yield "drive", drives, self.drive_depth

    def _workspace(self) -> Path | None:
        try:
            raw = self.workspace.get()
        except Exception:
            return None
        return self._valid(Path(raw)) if raw else None

    def _valid(self, path: Path) -> Path | None:
        """The real folder if it still exists and passes every security rule."""
        try:
            real = self.policy.check(path, mutating=False, must_exist=True)
            return real if real.is_dir() else None
        except (SecurityError, OSError):
            return None

    def _remembered(self, key: str) -> Path | None:
        try:
            stored = self.memory.lookup(key)
        except Exception:
            return None
        if not stored:
            return None
        real = self._valid(Path(stored))
        if real is None:                                # deleted, moved or no longer allowed
            try:
                self.memory.forget(key)
            except Exception:
                pass
        return real

    def _touch(self, key: str) -> None:
        try:
            self.memory.touch(key)
        except Exception:
            pass

    def _inspect(self, path: Path):
        """(modified, items, capped), or None when the folder can't be opened."""
        try:
            modified = os.stat(path).st_mtime
            items = 0
            with os.scandir(path) as it:
                for _ in it:
                    items += 1
                    if items >= COUNT_CAP:
                        return modified, items, True
            return modified, items, False
        except OSError:
            return None

    def _where(self, path: Path, ws) -> str:
        if ws is not None and is_within(path, ws):
            return "your workspace"
        inside = [r for r in self.policy.roots if is_within(path, r)]
        if not inside:
            return "elsewhere"
        root = max(inside, key=lambda r: len(str(r)))
        return f"on drive {root}" if self.is_drive(root) else f"in {root.name}"

    @staticmethod
    def _cand(path: Path, det, where: str, match: str, score: float) -> Candidate:
        modified, items, capped = det
        return Candidate(str(path), str(path.parent), path.name, where, match, float(score),
                         modified, items, capped)

    @staticmethod
    def _note(trace, name, path, how) -> None:
        if trace is not None:
            trace.append(f"'{name}' \u2192 {path} ({how})")

    @staticmethod
    def _ask(name, key, kind, cands, *, limited=False) -> AmbiguousFolder:
        shown = tuple(cands[:MAX_SHOWN])
        if kind == "conflict":
            message = (f"More than one folder is called '{name}'. Choose the one you mean "
                       "in the panel on the right.")
        elif limited:
            message = (f"I found a folder called '{name}', but the search was limited, so I "
                       "can't be sure it's the only one. Please confirm it.")
        else:
            message = (f"I couldn't find a folder called '{name}', but these are close. "
                       "Nothing is chosen until you pick one.")
        detail = message + " Candidates: " + "; ".join(c.path for c in shown)
        return AmbiguousFolder(FolderChoice(name, key, kind, message, shown), detail)
