from __future__ import annotations

from dataclasses import dataclass, field

from backend.schemas.task import Task
from backend.security.paths import PathPolicy
from backend.security.readrules import read_problems
from backend.tools.filesystem.common import ToolError
from backend.tools.filesystem.readtext import read_text
from backend.tools.filesystem.scan import ScanResult, scan, stat_info

from .answers import Answer, AnswerError, build_answer, build_info, human_size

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
                       ans.headline, ans.lines)


def _listing(task, policy, planned, scans, meta) -> ReadSummary:
    p, tid = task.parameters, task.task_id
    scope = policy.resolve_folder(p["scope"], planned)
    recursive = task.action == "search_files" and p.get("recursive", True)
    result = scan(scope, recursive=recursive, filenames=p.get("filenames", []),
                  names=p.get("names", []), file_types=p["file_types"],
                  date_filter=p["date_filter"], kind=p.get("kind"),
                  is_protected=policy.is_protected)
    meta[tid] = (str(scope), recursive)
    if not any(p.get(k) for k in ("sort", "limit", "details", "answer")):
        scans[tid] = result                      # a plain listing, shown as before
        shown = str(scope) + (" (top level only)"
                              if task.action == "search_files" and not recursive else "")
        return ReadSummary(tid, task.action, shown, len(result.items), result.truncated,
                           [i.path for i in result.items[:SAMPLE]])
    ans = build_answer(result.items, result.truncated, scope=str(scope), recursive=recursive,
                       kind=p.get("kind"), sort=p.get("sort"), limit=p.get("limit"),
                       details=bool(p.get("details")), answer=p.get("answer"))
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