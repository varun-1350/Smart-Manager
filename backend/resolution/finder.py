from __future__ import annotations

import os
from backend.cancellation import checkpoint
import stat
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from backend.security.pathutil import is_link, norm

from .matching import FUZZY_CUTOFF, fuzzy_score
from .models import name_key

# Folders we look AT (they can match) but never look INSIDE: huge, generated or system.
SKIP_DESCENT = frozenset({"node_modules", "__pycache__", "site-packages", "venv", ".venv",
                          "$recycle.bin", "system volume information", "appdata", "windows"})


@dataclass
class SearchState:
    max_dirs: int
    deadline: float
    clock: Callable[[], float]
    visited: int = 0
    incomplete: bool = False
    names: list[tuple[str, Path]] = field(default_factory=list)   # every folder looked at

    def exhausted(self) -> bool:
        return self.visited >= self.max_dirs or self.clock() >= self.deadline


def find_exact(state: SearchState, roots, key: str, max_depth: int,
               is_protected: Callable[[Path], bool]) -> list[Path]:
    """Folders whose name equals `key`, breadth first, bounded by depth and by the shared
    budget. Never follows links, never enters or offers protected folders."""
    matches: dict[str, Path] = {}

    def done() -> list[Path]:
        return sorted(matches.values(), key=lambda p: str(p).casefold())

    for root in roots:
        if root.name:
            state.names.append((name_key(root.name), root))
            if name_key(root.name) == key:
                matches.setdefault(norm(root), root)
        queue = deque([(root, 0)])
        while queue:
            current, depth = queue.popleft()
            if state.exhausted():
                state.incomplete = True
                return done()
            state.visited += 1
            try:
                with os.scandir(current) as it:
                    for entry in it:
                        checkpoint()
                        if state.clock() >= state.deadline or len(state.names) >= max(20_000, state.max_dirs):
                            state.incomplete = True
                            return done()
                        try:
                            st = entry.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        if not stat.S_ISDIR(st.st_mode) or is_link(st):
                            continue
                        path = Path(entry.path)
                        if is_protected(path):
                            continue
                        k = name_key(entry.name)
                        state.names.append((k, path))
                        if k == key:
                            matches.setdefault(norm(path), path)
                        if (depth + 1 < max_depth and not entry.name.startswith(".")
                                and entry.name.casefold() not in SKIP_DESCENT):
                            queue.append((path, depth + 1))
            except InterruptedError:
                raise
            except OSError:
                state.incomplete = True
                continue
    return done()


def fuzzy_matches(state: SearchState, key: str, limit: int = 5) -> list[tuple[float, Path]]:
    """Close (not equal) names among the folders already looked at, best first."""
    best: dict[str, tuple[float, Path]] = {}
    for k, path in state.names:
        checkpoint()
        if state.clock() >= state.deadline:
            state.incomplete = True
            break
        if k == key:
            continue
        score = fuzzy_score(key, k)
        if score >= FUZZY_CUTOFF:
            n = norm(path)
            if n not in best or score > best[n][0]:
                best[n] = (score, path)
    ranked = sorted(best.values(), key=lambda sp: (-sp[0], str(sp[1]).casefold()))
    return ranked[:limit]
