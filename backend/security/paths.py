from __future__ import annotations

import copy
import difflib
import os
import re
from pathlib import Path
from typing import Callable, Mapping

from .config import SecurityConfig
from .errors import SecurityError
from .pathutil import (DRIVE_ABS, check_absolute_text, check_plain_name, is_within, norm,
                       same_path)


class PathPolicy:
    def __init__(self, config: SecurityConfig,
                 recent_provider: Callable[[], list] | None = None, resolver=None):
        self.config = config
        # Files the conversation touched recently. A bare name may match one of these, but it
        # is only ever a hint: every match still goes through check().
        self.recent_provider = recent_provider or (lambda: [])
        self.resolver = resolver              # optional FolderResolver (smart folder names)
        self.previous: tuple[str, ...] = ()
        self.choices: dict[str, str] = {}     # folders the user picked for THIS request
        self.trace: list[str] | None = None   # notes on how names were resolved
        self.clash_decisions: dict = {}       # (source, existing) -> "replace" | "keep_both"
        self.cache: dict | None = None        # one lookup per name per preparation
        self._roots = tuple(Path(os.path.realpath(str(r))) for r in config.allowed_roots)
        self._protected = tuple(Path(os.path.realpath(str(p))) for p in config.protected_paths)

    @property
    def roots(self) -> tuple[Path, ...]:
        return self._roots

    def with_choices(self, mapping: Mapping[str, str]) -> "PathPolicy":
        """A copy that resolves these names to the folders the user picked."""
        clone = copy.copy(self)
        clone.choices = {**self.choices, **mapping}
        return clone

    def with_clash_decisions(self, mapping) -> "PathPolicy":
        """A copy that applies the user's choices for name clashes."""
        clone = copy.copy(self)
        clone.clash_decisions = {**self.clash_decisions, **mapping}
        return clone

    def scoped(self) -> "PathPolicy":
        """A copy with its own notes and lookup cache, for one preparation."""
        clone = copy.copy(self)
        clone.trace, clone.cache = [], {}
        return clone

    def is_protected(self, path) -> bool:
        """Cheap test used while scanning: skip anything inside a protected location."""
        return any(is_within(path, p) for p in self._protected)

    # ------------------------------------------------------------ the one gate
    def check(self, path, *, mutating: bool, must_exist: bool = False) -> Path:
        """Return the real path if it is allowed, else raise SecurityError.
        The executor must call this again immediately before every change."""
        lexical = Path(os.path.abspath(str(path)))
        real = Path(os.path.realpath(str(path)))
        if not same_path(lexical, real):
            raise SecurityError(f"'{lexical}' goes through a link, shortcut or junction, "
                                "which isn't allowed.")
        root = next((r for r in self._roots if is_within(real, r)), None)
        if root is None:
            raise SecurityError(f"'{real}' is outside the folders I'm allowed to use.")
        for prot in self._protected:
            if is_within(real, prot):
                raise SecurityError(f"'{real}' is in a protected location.")
            if mutating and is_within(prot, real):
                raise SecurityError(f"'{real}' contains a protected location, "
                                    "so I can't change it.")
        if mutating and same_path(real, root):
            raise SecurityError(f"'{real}' is one of your main folders. I can change what's "
                                "inside it, not the folder itself.")
        if must_exist and not real.exists():
            raise SecurityError(f"'{real}' doesn't exist.")
        return real

    # ------------------------------------------------------- finding by name
    def _by_resolver(self, name: str) -> Path:
        return self.resolver.resolve(name, choices=self.choices, trace=self.trace,
                                     cache=self.cache)

    def _recent_matches(self, key: str, folder: bool) -> list[Path]:
        try:
            raw_paths = list(self.recent_provider())
        except Exception:
            return []
        out: list[Path] = []
        for raw in raw_paths:
            p = Path(raw)
            if p.name.casefold() != key:
                continue
            try:
                if not p.exists() or (folder and not p.is_dir()):
                    continue
                out.append(self.check(p, mutating=False))
            except (SecurityError, OSError):
                continue                      # moved, deleted or no longer allowed
        return out

    def _suggestions(self, name: str, folder: bool) -> str:
        names: set[str] = set()
        for root in self._roots:
            if root.name:
                names.add(root.name)
            try:
                with os.scandir(root) as it:
                    for entry in it:
                        if not folder or entry.is_dir(follow_symlinks=False):
                            names.add(entry.name)
            except OSError:
                continue
        try:
            names.update(Path(r).name for r in self.recent_provider() if Path(r).name)
        except Exception:
            pass
        lowered = {n.casefold(): n for n in names}
        close = difflib.get_close_matches(name.casefold(), list(lowered), n=3, cutoff=0.75)
        return ", ".join(lowered[c] for c in close)

    def _find_by_name(self, name: str, *, folder: bool) -> Path:
        """A bare name matches the top level of an allowed folder or something the
        conversation touched recently. It must match exactly once."""
        check_plain_name(name)
        key = name.casefold()
        hits: dict[str, Path] = {}
        for root in self._roots:
            options = [root] if root.name.casefold() == key else []
            options.append(root / name)
            for cand in options:
                if cand.exists() and (cand.is_dir() or not folder):
                    hits[norm(cand)] = cand
        for cand in self._recent_matches(key, folder):
            hits.setdefault(norm(cand), cand)
        kind = "a folder" if folder else "a file or folder"
        if not hits:
            if self.resolver is not None and not os.path.splitext(name)[1]:
                return self._by_resolver(name)      # may be a folder deeper than the top level
            hint = self._suggestions(name, folder)
            raise SecurityError(f"I can't find {kind} called '{name}' in your allowed "
                                f"folders.{f' Did you mean: {hint}?' if hint else ''} "
                                "Otherwise please give its full path.")
        if len(hits) > 1:
            where = ", ".join(str(p) for p in hits.values())
            example = next(iter(hits.values()))
            raise SecurityError(f"'{name}' matches more than one place ({where}). Please say "
                                f"which one, for example '{example.parent.name}\\{name}', "
                                "or give the full path.")
        return next(iter(hits.values()))

    def _folder_by_name(self, name: str, planned: Mapping[str, Path] | None) -> Path:
        """A folder by name; folders an earlier step of the same plan will create count too."""
        planned = planned or {}
        hits = [p for p in planned.values() if p.name.casefold() == name.casefold()]
        if len(hits) > 1:
            raise SecurityError(f"'{name}' is created more than once in this plan.")
        if hits:
            return hits[0]
        if self.resolver is not None:
            return self._by_resolver(name)
        return self._find_by_name(name, folder=True)

    def _resolve_relative(self, rel, planned: Mapping[str, Path] | None = None) -> Path:
        """'Archive\\Hello.txt': the first part is a folder found by name, the rest is
        appended. Every part must be a plain name, so '..' can never appear."""
        if not isinstance(rel, str) or not rel.strip():
            raise SecurityError("The path is empty.")
        if DRIVE_ABS.match(rel) or rel.startswith(("\\", "/")):
            raise SecurityError("That isn't a relative path.")
        parts = [p for p in re.split(r"[\\/]+", rel) if p]
        if not parts:
            raise SecurityError("The path is empty.")
        for part in parts:
            check_plain_name(part, "path part")
        return self._folder_by_name(parts[0], planned).joinpath(*parts[1:])

    # ------------------------------------------------------------- resolvers
    def resolve_folder(self, spec: dict | None,
                       planned: Mapping[str, Path] | None = None) -> Path:
        """A folder to read from or write into. `planned` holds folders that earlier
        tasks in the same plan will create."""
        planned = planned or {}
        if spec is None:
            path = self.config.default_scope
        elif set(spec) == {"path"}:
            path = Path(check_absolute_text(spec["path"]))
        elif set(spec) == {"name"}:
            path = self._folder_by_name(check_plain_name(spec["name"], "folder name"), planned)
        elif set(spec) == {"relative"}:
            path = self._resolve_relative(spec["relative"], planned)
        else:
            raise SecurityError("I don't understand which folder you mean.")
        will_exist_later = norm(path) in planned
        real = self.check(path, mutating=False, must_exist=not will_exist_later)
        if real.exists() and not real.is_dir():
            raise SecurityError(f"'{real}' isn't a folder.")
        return real

    def resolve_existing(self, item: dict, *, mutating: bool) -> Path:
        """An existing file/folder the user named: {'path'}, {'relative'} or {'filename'/'name'}."""
        if set(item) == {"path"}:
            path = Path(check_absolute_text(item["path"]))
        elif set(item) == {"relative"}:
            path = self._resolve_relative(item["relative"])
        elif len(item) == 1 and set(item) <= {"filename", "name"}:
            path = self._find_by_name(next(iter(item.values())), folder=False)
        else:
            raise SecurityError("I don't understand which file you mean.")
        return self.check(path, mutating=mutating, must_exist=True)

    def resolve_new(self, params: dict, planned: Mapping[str, Path] | None = None) -> Path:
        """Where a NEW file/folder would be created. It must not already exist."""
        if "path" in params:
            full = Path(check_absolute_text(params["path"]))
            name = check_plain_name(full.name, "name")
            parent = self.resolve_folder({"path": str(full.parent)}, planned)
        else:
            name = check_plain_name(params["name"], "name")
            parent = self.resolve_folder(params.get("parent"), planned)
        target = self.check(parent / name, mutating=True)
        if target.exists():
            raise SecurityError(f"'{target}' already exists.")
        return target
