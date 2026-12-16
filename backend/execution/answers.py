from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backend.tools.filesystem.scan import FILE_TYPE_EXTENSIONS, FileInfo, ScanResult

MAX_LINES = 100

LEAD = {"size_desc": "Largest", "size_asc": "Smallest", "created_desc": "Newest",
        "created_asc": "Oldest (by creation)", "modified_desc": "Most recently modified",
        "modified_asc": "Least recently modified"}
SORT_TEXT = {"size_desc": "largest first", "size_asc": "smallest first",
             "created_desc": "newest created first", "created_asc": "oldest created first",
             "modified_desc": "most recently modified first",
             "modified_asc": "least recently modified first", "name_asc": "by name"}


class AnswerError(Exception):
    """A question can't be answered safely. The message is user-facing."""


@dataclass
class Answer:
    headline: str
    lines: list[str] = field(default_factory=list)
    shown: list[FileInfo] | None = None      # the items displayed; None for count/total answers
    count: int = 0


def human_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    value = float(n)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024
        if value < 1024 or unit == "TB":
            return f"{value:.1f}".rstrip("0").rstrip(".") + f" {unit}"
    return f"{n} B"


def fmt_time(ts) -> str:
    try:
        if not ts or ts <= 0:
            return "unknown"
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return "unknown"


def _value(i: FileInfo, sort: str):
    if sort.startswith("size"):
        return i.size
    return i.created if sort.startswith("created") else i.modified


def _sorted(items: list[FileInfo], sort: str) -> list[FileInfo]:
    if sort == "name_asc":
        return sorted(items, key=lambda i: (i.name.casefold(), i.path.casefold()))
    desc = sort.endswith("desc")
    return sorted(items, key=lambda i: (-_value(i, sort) if desc else _value(i, sort),
                                        i.name.casefold(), i.path.casefold()))


def describe(i: FileInfo, show: set[str], totals=None) -> str:
    parts = [i.path]
    if "size" in show:
        if i.is_dir and totals is not None:
            size = totals[i.path]
            parts.append("folder · size unavailable (incomplete)" if size is None else f"folder · {human_size(size)}")
        else:
            parts.append("folder" if i.is_dir else human_size(i.size))
    if "modified" in show:
        parts.append(f"modified {fmt_time(i.modified)}")
    if "created" in show:
        parts.append(f"created {fmt_time(i.created)}")
    return "   ".join(parts)


def _cap(lines: list[str]) -> list[str]:
    if len(lines) <= MAX_LINES:
        return lines
    return lines[:MAX_LINES] + [f"... and {len(lines) - MAX_LINES} more"]


def build_answer(items: list[FileInfo], truncated: bool, *, scope: str, recursive: bool,
                 kind: str | None = None, sort: str | None = None, limit: int | None = None,
                 details: bool = False, answer: str | None = None) -> Answer:
    """Count, total, sort, limit and describe a set of items. Refuses to rank or add up a
    list that was cut short, because the result would be wrong."""
    pool = [i for i in items if kind is None or (kind == "folder") == i.is_dir]
    noun = kind or "item"
    depth = " (including subfolders)" if recursive else " (not counting subfolders)"

    if answer == "count":
        word = noun if len(pool) == 1 else noun + "s"
        prefix = "At least " if truncated else ""
        return Answer(f"{prefix}{len(pool)} {word} in {scope}{depth}", [], None, len(pool))

    if answer == "total_size":
        if truncated:
            raise AnswerError("Too many files matched, so I can't add up their sizes "
                              "reliably. Please narrow it down.")
        files = [i for i in pool if not i.is_dir]
        word = "file" if len(files) == 1 else "files"
        skipped = " Folders themselves are not counted." if len(files) != len(pool) else ""
        return Answer(f"{human_size(sum(i.size for i in files))} in {len(files)} {word} "
                      f"in {scope}{depth}.{skipped}", [], None, len(pool))

    if (sort or limit) and truncated:
        raise AnswerError("Too many files matched, so I can't rank them reliably. "
                          "Please narrow the search.")
    notes: list[str] = []
    if truncated:
        notes.append("Stopped early: too many matches, so this list is incomplete.")
    if sort and sort.startswith("size"):
        folders = sum(1 for i in pool if i.is_dir)
        pool = [i for i in pool if not i.is_dir]
        noun = "file"
        if folders:
            notes.append(f"{folders} folder(s) skipped: folders have no size of their own.")

    ordered = _sorted(pool, sort) if sort else list(pool)
    if limit and len(ordered) > limit:
        if sort and sort != "name_asc" and _value(ordered[limit - 1], sort) == _value(ordered[limit], sort):
            notes.append("Other items have the same value as the last one shown.")
        ordered = ordered[:limit]
    if not ordered:
        return Answer(f"No {noun}s found in {scope}", notes, [], 0)

    show: set[str] = set()
    if details:
        show |= {"size", "modified", "created"}
    if sort and sort != "name_asc":
        show.add(sort.split("_")[0])
    lines = _cap([describe(i, show) for i in ordered]) + notes
    n = len(ordered)
    if limit == 1 and sort in LEAD:
        head = f"{LEAD[sort]} {noun} in {scope}:"
    else:
        head = f"{n} {noun if n == 1 else noun + 's'} in {scope}" + (f", {SORT_TEXT[sort]}" if sort else "")
    return Answer(head, lines, ordered, n)


def type_text(info: FileInfo) -> str:
    if info.is_dir:
        return "Folder"
    ext = Path(info.name).suffix.lower()
    if not ext:
        return "File with no extension"
    for kind, exts in FILE_TYPE_EXTENSIONS.items():
        if ext in exts:
            return f"{'PDF' if kind == 'pdf' else kind.capitalize()} file ({ext})"
    return f"{ext[1:].upper()} file ({ext})"


def build_info(info: FileInfo, fields: list[str], folder: ScanResult | None) -> Answer:
    created, modified = fmt_time(info.created), fmt_time(info.modified)
    if info.is_dir:
        items = folder.items if folder else []
        files = [i for i in items if not i.is_dir]
        early = "at least " if folder and folder.truncated else ""
        head = (f"{info.name} is a folder with {early}{len(files)} file(s) and "
                f"{len(items) - len(files)} folder(s), {human_size(sum(i.size for i in files))} "
                "in its files (not counting subfolders)")
        lines = []
        if not fields or "created" in fields:
            lines.append(f"Created: {created}")
        if not fields or "modified" in fields:
            lines.append(f"Modified: {modified}")
        return Answer(head, lines, [info], 1)
    kind = type_text(info)
    if fields:
        parts = {"size": human_size(info.size), "type": kind,
                 "created": f"created {created}", "modified": f"modified {modified}"}
        text = ", ".join(parts[f] for f in ("size", "type", "created", "modified") if f in fields)
        return Answer(f"{info.name}: {text}", [], [info], 1)
    return Answer(info.name, [f"Type: {kind}",
                              f"Size: {human_size(info.size)} ({info.size:,} bytes)",
                              f"Created: {created}", f"Modified: {modified}",
                              f"Location: {Path(info.path).parent}"], [info], 1)
