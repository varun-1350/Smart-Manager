from __future__ import annotations

import os
import time
from backend.nlp.result import Filters
from backend.nlp.conditions import compile_condition
from backend.cancellation import checkpoint
import stat
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable

MAX_RESULTS = 500
MAX_VISITED = 100_000

FILE_TYPE_EXTENSIONS = {
    "pdf": {".pdf"},
    "image": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"},
    "document": {".doc", ".docx", ".odt", ".rtf"},
    "spreadsheet": {".xls", ".xlsx", ".csv", ".ods"},
    "presentation": {".ppt", ".pptx", ".odp"},
    "text": {".txt", ".md", ".log"},
    "video": {".mp4", ".mkv", ".avi", ".mov", ".wmv"},
    "audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a"},
    "archive": {".zip", ".rar", ".7z"},
}

_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_LINK_TAGS = {getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C),
              getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)}   # symlink, junction


@dataclass(frozen=True)
class FileInfo:
    path: str
    name: str
    is_dir: bool
    size: int
    modified: float
    created: float


@dataclass
class ScanResult:
    items: list[FileInfo] = field(default_factory=list)
    truncated: bool = False      # more matches existed than we are willing to return


    skipped: int = 0
    excluded: int = 0


class _TooMany(Exception):
    pass


def is_link(st: os.stat_result) -> bool:
    """Symlinks and junctions. Cloud placeholders (OneDrive) are other reparse types, so
    they are NOT treated as links."""
    if stat.S_ISLNK(st.st_mode):
        return True
    if getattr(st, "st_file_attributes", 0) & _REPARSE:
        return getattr(st, "st_reparse_tag", 0) in _LINK_TAGS
    return False


def _extensions(file_types) -> set[str] | None:
    if not file_types:
        return None
    exts: set[str] = set()
    for kind in file_types:
        exts |= {kind} if kind.startswith(".") else FILE_TYPE_EXTENSIONS.get(kind, set())
    return exts                  # an unknown type gives an empty set, which matches nothing


def _in_range(st: os.stat_result, df: dict) -> bool:
    ts = getattr(st, "st_birthtime", st.st_ctime) if df["field"] == "created" else st.st_mtime
    day = datetime.fromtimestamp(ts).date()
    if df.get("start") and day < date.fromisoformat(df["start"]):
        return False
    if df.get("end") and day >= date.fromisoformat(df["end"]):
        return False
    return True


def _matches(name, is_dir, st, exts, wanted_files, wanted_names, df) -> bool:
    if exts is not None and (is_dir or os.path.splitext(name)[1].lower() not in exts):
        return False
    if wanted_files or wanted_names:
        cf = name.casefold()
        if not (cf in wanted_files or any(n in cf for n in wanted_names)):
            return False
    return df is None or _in_range(st, df)


def _kind_ok(kind: str | None, is_dir: bool) -> bool:
    return kind is None or (kind == "folder") == is_dir


def scan(root: Path, *, recursive: bool, filenames=(), names=(), file_types=(),
         filters: Filters | None = None,
         date_filter: dict | None = None, kind: str | None = None, sort: str | None = None,
         is_protected: Callable[[str], bool] = lambda path: False) -> ScanResult:
    """Read-only. Never follows links/junctions and skips protected folders, so every
    result is inside `root`. AND between criteria, OR within one:
    filenames = exact name, names = part of the name, file_types = extension group."""
    exts = _extensions(list(file_types))
    f = filters or Filters()
    excluded_names = {s.casefold() for s in [f.exclude_name, *f.additional_names] if s}
    unmatched = excluded_names.copy()
    excluded = _extensions([f.exclude_type]) if f.exclude_type else set()
    condition = compile_condition(f.condition) if f.condition else None
    now = time.time() if f.hours or condition else 0

    def allowed(name, is_dir, st):
        if condition and (is_dir or not condition(name, st, now)):
            return False
        if f.minimum is not None and (is_dir or st.st_size < f.minimum):
            return False
        if f.maximum is not None and (is_dir or st.st_size > f.maximum):
            return False
        if f.hours:
            stamp = getattr(st, "st_birthtime", st.st_ctime) if f.created else st.st_mtime
            if not now - 3600 * f.hours <= stamp <= now:
                return False
        return f.name_contains.casefold() in name.casefold()
    wanted_files = {f.casefold() for f in filenames}
    wanted_names = [n.casefold() for n in names]
    items: list[FileInfo] = []
    skipped = 0
    excluded_count = 0
    truncated, visited, stack = False, 0, [str(root)]
    try:
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    for entry in it:
                        checkpoint()
                        visited += 1
                        if visited > MAX_VISITED:
                            raise _TooMany
                        try:
                            st = entry.stat(follow_symlinks=False)
                        except OSError:
                            skipped += 1
                            continue
                        if is_link(st):
                            continue
                        is_dir = stat.S_ISDIR(st.st_mode)
                        if is_protected(entry.path):
                            continue
                        if excluded_names:
                            names = {entry.name.casefold()}
                            if not f.additional_names and "." not in f.exclude_name:
                                names.add(os.path.splitext(entry.name)[0].casefold())
                            if not names.isdisjoint(excluded_names):
                                unmatched.difference_update(names)
                                excluded_count += 1
                                continue
                        if excluded and not is_dir and os.path.splitext(entry.name)[1].lower() in excluded:
                            excluded_count += 1
                            continue
                        if (_kind_ok(kind, is_dir)
                                and (filters is None or allowed(entry.name, is_dir, st))
                                and _matches(entry.name, is_dir, st, exts, wanted_files, wanted_names,
                                             date_filter)):
                            if len(items) >= MAX_RESULTS:
                                raise _TooMany
                            items.append(FileInfo(entry.path, entry.name, is_dir, st.st_size,
                                                  st.st_mtime, getattr(st, "st_birthtime", st.st_ctime)))
                        if is_dir and recursive and not f.shallow:
                            stack.append(entry.path)
            except InterruptedError:
                raise
            except OSError as exc:
                if current == str(root):
                    raise PermissionError(f"Cannot read folder {root}: {exc}") from exc
                skipped += 1
    except _TooMany:
        truncated = True
    if sort in ("created_desc", "modified_desc"):
        attr = "created" if sort == "created_desc" else "modified"
        items.sort(key=lambda i: (-getattr(i, attr), i.path.casefold()))   # newest first
    else:
        items.sort(key=lambda i: i.path.casefold())      # stable order, so the digest is stable
    return ScanResult(items, truncated or bool(skipped), skipped, 0 if unmatched else excluded_count)

def stat_info(path) -> FileInfo:
    """Metadata of ONE item the security layer already approved (it refuses links)."""
    p = Path(path)
    st = os.stat(p)
    return FileInfo(str(p), p.name or str(p), stat.S_ISDIR(st.st_mode), st.st_size,
                    st.st_mtime, getattr(st, "st_birthtime", st.st_ctime))


def folder_totals(items, policy):
    """Compute logical sizes with a shared traversal budget. None means incomplete."""
    remaining = MAX_VISITED
    totals = {}
    for folder in items:
        if not folder.is_dir:
            continue
        pending = [folder.path]
        total = 0
        complete = True
        while pending and remaining:
            checkpoint()
            current = pending.pop()
            try:
                if is_link(os.lstat(current)) or policy.is_protected(current):
                    complete = False
                    continue
                with os.scandir(current) as entries:
                    for entry in entries:
                        checkpoint()
                        if not remaining:
                            complete = False
                            break
                        remaining -= 1
                        st = entry.stat(follow_symlinks=False)
                        if is_link(st) or policy.is_protected(entry.path):
                            complete = False
                        elif stat.S_ISDIR(st.st_mode):
                            pending.append(entry.path)
                        elif stat.S_ISREG(st.st_mode):
                            total += st.st_size
            except InterruptedError:
                raise
            except OSError:
                complete = False
        totals[folder.path] = total if complete and not pending else None
    return totals
