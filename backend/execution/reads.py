from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from backend.cancellation import checkpoint
from backend.nlp.result import Filters
from backend.schemas.task import Task
from backend.security.paths import PathPolicy
from backend.security.readrules import is_sensitive_name, read_problems
from backend.tools.filesystem.common import ToolError, sha256_file
from backend.tools.filesystem.readtext import read_text
from backend.tools.filesystem.scan import ScanResult, scan, stat_info, _extensions, folder_totals

from .answers import Answer, AnswerError, build_answer, build_info, human_size, describe

SAMPLE = 20


@dataclass
class ReadSummary:
    task_id: str
    action: str
    scope: str
    count: int
    truncated: bool
    sample: list[str]
    headline: str = ""
    lines: list[str] = field(default_factory=list)      # safe to store in history
    private: list[str] = field(default_factory=list)    # file contents: shown, never stored
    entries: list[dict] = field(default_factory=list)
    selection: str = ""
    keepers: dict = field(default_factory=dict)


def _entries(items):
    return [{"path": item.path, "is_dir": item.is_dir} for item in items]


def run_read(task: Task, policy: PathPolicy, planned: dict, scans: dict, meta: dict) -> ReadSummary:
    """Run one read-only task. `scans` keeps each listing's results so later steps can use
    them; `meta` keeps (scope, recursive) for each."""
    try:
        if task.action in ("search_files", "list_files"):
            return _listing(task, policy, planned, scans, meta)
        if task.action == "refine_results":
            return _refine(task, scans, meta)
        if task.action == "file_info":
            return _file_info(task, policy)
        if task.action == "read_text_file":
            return _read_file(task, policy)
    except (ToolError, OSError) as exc:
        raise AnswerError(str(exc)) from exc
    raise AnswerError(f"I can't run '{task.action}' as a read.")


def _from_answer(task: Task, scope: str, ans: Answer, result: ScanResult, scans: dict) -> ReadSummary:
    tid = task.task_id
    shown = ans.shown
    # What later steps can refer to: what was shown, or the full listing for count/total answers.
    scans[tid] = ScanResult(list(shown), False) if shown is not None else result
    sample = [i.path for i in shown[:SAMPLE]] if shown is not None else []
    return ReadSummary(tid, task.action, scope, ans.count, result.truncated, sample,
                       ans.headline, ans.lines, entries=_entries((shown or [])[:len(ans.lines)]))


def _duplicates(policy, result, keep="", keepers=None):
    if result.truncated:
        raise AnswerError("Too many files for duplicate comparison. Narrow the search.")
    sizes = defaultdict(list)
    for item in result.items:
        if not item.is_dir and not is_sensitive_name(item.name):
            sizes[item.size].append(item)
    hashes = defaultdict(list)
    budget = 128 * 1024 * 1024
    for group in sizes.values():
        if len(group) < 2:
            continue
        for item in group:
            checkpoint()
            path = policy.check(item.path, mutating=False, must_exist=True)
            budget -= path.stat().st_size
            if budget < 0:
                raise AnswerError("Duplicate comparison is limited to 128 MiB. Narrow the search.")
            digest = sha256_file(path)
            if stat_info(path) != item:
                raise AnswerError("A file changed during comparison. Please search again.")
            hashes[digest].append(item)
    matches = []
    for digest, group in hashes.items():
        if len(group) < 2:
            continue
        if keep:
            if keep.startswith("name="):
                chosen = [item for item in group if item.name.casefold() == keep[5:]]
                if len(chosen) != 1:
                    raise AnswerError("Name one unique copy to keep in every matching group or narrow the search.")
                group.remove(chosen[0])
                group.insert(0, chosen[0])
            else:
                sign = {"first": 0, "oldest": 1, "newest": -1}[keep]
                group.sort(key=lambda i: (sign * i.modified, i.path.casefold()))
            survivor, *group = group
            for item in group:
                keepers[item.path] = (survivor.path, digest)
        matches.extend(group)
    return ScanResult(matches)


def _content_matches(policy, result, filters):
    if result.truncated:
        raise AnswerError("Too many files for content search. Please narrow the folder.")
    matches = []
    budget = 8 * 1024 * 1024
    pattern = re.escape(filters.content)
    if filters.whole_word:
        pattern = rf"\b{pattern}\b"
    matcher = re.compile(pattern, re.I)
    for item in result.items:
        checkpoint()
        path = policy.check(item.path, mutating=False, must_exist=True)
        if read_problems(policy.config, path):
            continue
        budget -= item.size
        if budget < 0 or item.size > 1024 * 1024:
            raise AnswerError("Content search supports 1 MiB per text file and 8 MiB total. Narrow the search.")
        data = read_text(path, max_bytes=1048576, max_chars=1048576, max_lines=1048576)
        if data.truncated:
            raise AnswerError("A file changed or was too long. Please narrow the search.")
        if matcher.search(data.text):
            matches.append(item)
    return ScanResult(matches)


def _selection(p, filters, recursive):
    parts = list(p["file_types"])
    if not p.get("previous"):
        parts.append("including subfolders" if recursive else "top level only")
    if filters:
        if filters.condition:
            parts.append(filters.condition)
        if filters.keep:
            parts.append("keep " + filters.keep.removeprefix("name=") + " in each group")
        if filters.exclude_name or filters.exclude_type:
            excluded = [filters.exclude_name or filters.exclude_type, *filters.additional_names]
            parts.append("except " + ", ".join(excluded))
        if filters.minimum is not None:
            parts.append(f"at least {filters.minimum:,} bytes")
        if filters.maximum is not None:
            parts.append(f"at most {filters.maximum:,} bytes")
        if filters.hours:
            parts.append(f"{'created' if filters.created else 'modified'} in the last {filters.hours} hours")
        if filters.name_contains:
            parts.append(f"name contains {filters.name_contains}")
    return " · ".join(parts)


def _listing(task, policy, planned, scans, meta) -> ReadSummary:
    p, tid = task.parameters, task.task_id
    keepers = {}
    recursive = task.action == "search_files" and p.get("recursive", True)
    filters = Filters(**p["filters"]) if "filters" in p else None
    if p.get("previous"):
        if not policy.previous:
            raise AnswerError("Please list the files again.")
        scope = "previous results"
        exts = _extensions(p["file_types"])
        result = ScanResult()
        for path in policy.previous:
            checkpoint()
            info = stat_info(policy.check(path, mutating=False, must_exist=True))
            if exts is None or (not info.is_dir and any(info.name.lower().endswith(x) for x in exts)):
                result.items.append(info)
    else:
        scope = policy.resolve_folder(p["scope"], planned)
        result = scan(scope, recursive=recursive, filenames=p.get("filenames", []),
                      names=p.get("names", []), file_types=p["file_types"], filters=filters,
                      date_filter=p["date_filter"], kind=p.get("kind"),
                      is_protected=policy.is_protected)
        if (filters and (filters.exclude_name or filters.exclude_type) and not result.excluded
                and p.get("require_exclusion")):
            raise AnswerError("The exclusion didn't match anything. Check the name before changing files.")
        if filters and filters.content and not result.skipped:
            result = _content_matches(policy, result, filters)
            scope = f"{scope} (readable text files only)"
        if filters and filters.duplicates and not result.skipped:
            result = _duplicates(policy, result, filters.keep, keepers)
            label = f"keeping {filters.keep} per group" if filters.keep else "all matching copies"
            scope = f"{scope} ({label}, sensitive names skipped)"
    if result.skipped:
        raise AnswerError(f"Search incomplete. Could not read {result.skipped} entries. Check permissions.")
    meta[tid] = (str(scope), recursive)
    if not any(p.get(k) for k in ("sort", "limit", "details", "answer")):
        scans[tid] = result                      # a plain listing, shown as before
        shown = str(scope) + (" (top level only)"
                              if task.action == "search_files" and not recursive else "")
        return ReadSummary(tid, task.action, shown, len(result.items), result.truncated,
                           [i.path for i in result.items[:SAMPLE]], entries=_entries(result.items[:SAMPLE]),
                           selection=_selection(p, filters, recursive), keepers=keepers)
    ans = build_answer(result.items, result.truncated, scope=str(scope), recursive=recursive,
                       kind=p.get("kind"), sort=p.get("sort"), limit=p.get("limit"),
                       details=bool(p.get("details")), answer=p.get("answer"))
    if (p.get("details") and ans.shown and not recursive and not p.get("sort")
            and not p.get("limit")):
        totals = folder_totals(ans.shown, policy)
        ans.lines = [describe(i, {"size", "modified", "created"}, totals) for i in ans.shown]
        if totals:
            ans.headline += " (folder sizes include subfolders)"
        if result.truncated:
            ans.lines.append("Listing stopped early. Narrow your search to see more.")
    return _from_answer(task, str(scope), ans, result, scans)


def _refine(task, scans, meta) -> ReadSummary:
    p, tid = task.parameters, task.task_id
    source = p["from_task"]
    result = scans.get(source)
    if result is None:
        raise AnswerError("There are no earlier results to work on.")
    scope, recursive = meta[source]
    meta[tid] = (scope, recursive)
    ans = build_answer(result.items, result.truncated, scope=scope, recursive=recursive,
                       kind=p.get("kind"), sort=p.get("sort"), limit=p.get("limit"),
                       details=bool(p.get("details")), answer=p.get("answer"))
    return _from_answer(task, scope, ans, result, scans)


def _file_info(task, policy) -> ReadSummary:
    p = task.parameters
    path = policy.resolve_existing(p["target"], mutating=False)
    info = stat_info(path)
    folder = scan(path, recursive=False, is_protected=policy.is_protected) if info.is_dir else None
    if folder and folder.skipped:
        raise AnswerError(f"Folder information incomplete. Could not read {folder.skipped} entries.")
    ans = build_info(info, list(p.get("fields", [])), folder)
    return ReadSummary(task.task_id, task.action, str(path.parent), 1, False, [str(path)],
                       ans.headline, ans.lines)


def _read_file(task, policy) -> ReadSummary:
    path = policy.resolve_existing(task.parameters["target"], mutating=False)
    problems = read_problems(policy.config, path)
    if problems:
        raise AnswerError(" ".join(problems))
    data = read_text(path)
    if data.empty:
        return ReadSummary(task.task_id, task.action, str(path.parent), 1, False,
                           [str(path)], f"{path} is empty")
    public = []
    if data.truncated:
        public.append(f"Showing only the first {data.lines_shown} line(s): the file is larger.")
    return ReadSummary(task.task_id, task.action, str(path.parent), 1, False,
                       [str(path)], f"Contents of {path} ({human_size(data.size)}, {data.encoding})",
                       public, data.text.split("\n"))
