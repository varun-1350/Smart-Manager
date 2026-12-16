from __future__ import annotations
import re
from datetime import date

from backend.schemas.plan import ExecutionPlan
from backend.nlp.result import Filters
from backend.nlp.conditions import compile_condition
from backend.schemas.task import RiskLevel, Task

from .actions import ACTIONS, APPROVAL_RISKS, SUPPORTED_ACTIONS
from .errors import PlanningError
from .references import (MULTI_SELECTS, REFERENCE_ACTIONS, RESULT_PRODUCERS,
                         SINGLE_TARGET_ACTIONS)

MAX_TASKS = 20
CREATORS = frozenset({"create_folder", "create_text_file"})
SELECTS = frozenset({"largest", "smallest", "newest", "oldest",
                     "all", "remaining", "only", "created"})
TARGET_KEYS = frozenset({"path", "filename", "name", "relative"})
REF_KEYS = frozenset({"from_task", "select", "except_tasks"})

_RISK_ORDER = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.DESTRUCTIVE]
BASE_RISK = {action: risk for action, risk in ACTIONS.values()}
BASE_RISK["refine_results"] = RiskLevel.LOW

_PARAMS = {
    "create_zip": {"target", "output"},
    "extract_zip": {"target", "output"},
    "search_files": {"filenames", "names", "file_types", "date_filter", "scope"},
    "list_files": {"scope", "file_types", "date_filter"},
    "open_file": {"target"},
    "copy_path_to_clipboard": {"target"},
    "move_to_recycle_bin": {"targets"},
    "copy_file": {"targets", "destination"},
    "move_file": {"targets", "destination"},
    "rename_file": {"target", "new_name"},
    "file_info": {"target"},
    "read_text_file": {"target"},
}
_EDIT_PARAMS = {
    "append": {"target", "operation", "text"},
    "replace": {"target", "operation", "old_text", "new_text"},
}


def _fail(task: Task, msg: str) -> PlanningError:
    return PlanningError(f"Task {task.task_id} ({task.action}): {msg}")


def _has_ref(value) -> bool:
    if isinstance(value, dict):
        return "from_task" in value or any(_has_ref(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_ref(v) for v in value)
    return False


# ---------------------------------------------------------------- ordering
def execution_order(tasks: list[Task]) -> list[str]:
    """Dependency-respecting order (ties broken by original position).
    Raises on cycles. Dependencies must already be known to exist."""
    index = {t.task_id: i for i, t in enumerate(tasks)}
    waiting = {t.task_id: set(t.dependencies) for t in tasks}
    order: list[str] = []
    while waiting:
        ready = sorted((tid for tid, deps in waiting.items() if not deps), key=index.get)
        if not ready:
            raise PlanningError("The plan has a dependency cycle involving: "
                                + ", ".join(sorted(waiting)))
        order.append(ready[0])
        del waiting[ready[0]]
        for deps in waiting.values():
            deps.discard(ready[0])
    return order


# -------------------------------------------------------------- parameters
def _plain_str(task: Task, key: str, value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _fail(task, f"'{key}' must be a non-empty text value.")
    return value


def _check_date_filter(task: Task, df) -> None:
    if df is None:
        return
    if not isinstance(df, dict) or set(df) - {"text", "start", "end", "field", "assumed_year"}:
        raise _fail(task, "date_filter has an unexpected shape.")
    if df.get("field") not in ("modified", "created"):
        raise _fail(task, "date_filter field must be 'modified' or 'created'.")
    start, end = df.get("start"), df.get("end")
    if start is None and end is None:
        raise _fail(task, "date_filter has no dates.")
    try:
        lo = date.fromisoformat(start) if start else None
        hi = date.fromisoformat(end) if end else None
    except (TypeError, ValueError):
        raise _fail(task, "date_filter dates must be ISO dates.") from None
    if lo and hi and lo >= hi:
        raise _fail(task, "date_filter start must be before its end.")


def _check_str_list(task: Task, key: str) -> list:
    value = task.parameters[key]
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise _fail(task, f"'{key}' must be a list of text values.")
    return value

def _check_scope(task: Task, key: str, value, allow_none: bool) -> None:
    if value is None and allow_none:
        return
    if not (isinstance(value, dict) and len(value) == 1 and set(value) <= {"path", "name", "relative"}
            and all(isinstance(v, str) and v.strip() for v in value.values())):
        raise _fail(task, f"'{key}' must be a folder name or path.")
    if ".." in re.split(r"[\\/]", next(iter(value.values()))):
        raise _fail(task, f"'{key}' can't contain '..'.")

_LIST_OPTIONS = frozenset({"kind", "sort", "limit", "details", "answer"})
_OPTIONAL = {"search_files": _LIST_OPTIONS | {"recursive", "filters", "require_exclusion"},
             "move_file": {"size_condition", "condition"}, "copy_file": {"size_condition", "condition"},
             "move_to_recycle_bin": {"size_condition", "condition"},
             "list_files": _LIST_OPTIONS | {"previous", "filters", "require_exclusion"},
             "file_info": frozenset({"fields"})}
_KINDS = frozenset({"file", "folder"})
_SORTS = frozenset({"size_desc", "size_asc", "created_desc", "created_asc",
                    "modified_desc", "modified_asc", "name_asc"})
_ANSWERS = frozenset({"count", "total_size"})
_INFO_FIELDS = frozenset({"size", "type", "created", "modified"})


def _check_listing_options(task: Task) -> None:
    p = task.parameters
    if "size_condition" in p:
        bounds = p["size_condition"]
        if (not isinstance(bounds, dict) or set(bounds) != {"minimum", "maximum"} or
                any(v is not None and (type(v) is not int or v < 0) for v in bounds.values())):
            raise _fail(task, "Invalid file size condition.")
    if "condition" in p:
        try:
            if "size_condition" not in p:
                raise ValueError
            compile_condition(p["condition"])
        except ValueError:
            raise _fail(task, "Invalid file condition.") from None
    if "previous" in p and p["previous"] is not True:
        raise _fail(task, "Invalid result reference.")
    if "require_exclusion" in p and (p["require_exclusion"] is not True or "filters" not in p):
        raise _fail(task, "Invalid exclusion requirement.")
    if "filters" in p:
        try:
            f = Filters(**p["filters"])
            if not isinstance(f.additional_names, list) or not all(isinstance(s, str) for s in f.additional_names):
                raise ValueError
            if f.condition:
                compile_condition(f.condition)
            if not isinstance(f.keep, str) or (f.keep not in ("", "oldest", "newest", "first")
                    and not f.keep.startswith("name=")) or (f.keep and not f.duplicates):
                raise ValueError
            if (any(v is not None and (type(v) is not int or v < 0)
                    for v in (f.minimum, f.maximum, f.hours))
                    or any(type(v) is not bool for v in (f.created, f.shallow, f.whole_word, f.duplicates))
                    or any(not isinstance(v, str) for v in
                           (f.content, f.name_contains, f.exclude_name, f.exclude_type))
                    or (f.hours is not None and not 1 <= f.hours <= 99999)
                    or (f.maximum is not None and f.maximum < (f.minimum or 0))):
                raise ValueError
        except (ValueError, TypeError):
            raise _fail(task, "Invalid search filters.") from None
    if "kind" in p and p["kind"] not in _KINDS:
        raise _fail(task, "'kind' must be 'file' or 'folder'.")
    if "sort" in p and p["sort"] not in _SORTS:
        raise _fail(task, f"'sort' must be one of {sorted(_SORTS)}.")
    if "limit" in p and not (type(p["limit"]) is int and 1 <= p["limit"] <= 100):
        raise _fail(task, "'limit' must be a whole number from 1 to 100.")
    if "details" in p and p["details"] is not True:
        raise _fail(task, "'details' must be true when present.")
    if "answer" in p and p["answer"] not in _ANSWERS:
        raise _fail(task, "'answer' must be 'count' or 'total_size'.")
    if "recursive" in p and type(p["recursive"]) is not bool:
        raise _fail(task, "'recursive' must be true or false.")
    if "fields" in p and not (isinstance(p["fields"], list) and p["fields"]
                              and set(p["fields"]) <= _INFO_FIELDS):
        raise _fail(task, "'fields' must be a list of size, type, created or modified.")


def _check_refine(task: Task, by_id: dict[str, Task]) -> None:
    """refine_results works on the results of an earlier search/list it depends on."""
    p = task.parameters
    if "from_task" not in p or set(p) - ({"from_task"} | _LIST_OPTIONS):
        raise _fail(task, f"unexpected parameters: {sorted(p)}.")
    source = by_id.get(p["from_task"])
    if (source is None or source.task_id not in task.dependencies
            or source.action not in RESULT_PRODUCERS):
        raise _fail(task, "must work on the results of a search or list step it depends on.")
    _check_listing_options(task)
    if len(p) == 1:
        raise _fail(task, "has nothing to do with those results.")

def _check_params(task: Task, by_id: dict[str, Task]) -> None:
    keys, p = set(task.parameters), task.parameters
    if task.action == "refine_results":
        _check_refine(task, by_id)
        return
    if task.action in CREATORS:
        if keys not in ({"name"}, {"path"}, {"name", "parent"}):
            raise _fail(task, "needs 'name' (optionally with 'parent') or 'path'.")
        key = "name" if "name" in keys else "path"
        value = _plain_str(task, key, p[key])
        if key == "name" and ("/" in value or "\\" in value):
            raise _fail(task, "'name' must be a plain name, not a path.")
        if "parent" in keys:
            _check_scope(task, "parent", p["parent"], allow_none=False)
        return
    if task.action == "edit_text_file":
        expected = _EDIT_PARAMS.get(p.get("operation"))
        if expected is None or keys != expected:
            raise _fail(task, "needs operation 'append' (text) or 'replace' (old_text, new_text).")
        for k in expected - {"target", "operation"}:
            if not isinstance(p[k], str):
                raise _fail(task, f"'{k}' must be text.")
        if p["operation"] == "replace" and not p["old_text"]:
            raise _fail(task, "'old_text' can't be empty.")
        return
    required = _PARAMS[task.action]
    if not (required <= keys <= required | _OPTIONAL.get(task.action, frozenset())):
        raise _fail(task, f"unexpected parameters: {sorted(keys)}.")
    _check_listing_options(task)

    if task.action == "search_files":
        lists = [_check_str_list(task, k) for k in ("filenames", "names", "file_types")]
        _check_date_filter(task, p["date_filter"])
        _check_scope(task, "scope", p["scope"], allow_none=True)
        if (not any(lists) and p["date_filter"] is None and not p.get("kind")
                and not p.get("sort") and not p.get("limit")):
            raise _fail(task, "has nothing to search for.")
    elif task.action == "list_files":
        _check_str_list(task, "file_types")
        _check_date_filter(task, p["date_filter"])
        _check_scope(task, "scope", p["scope"], allow_none=True)
    elif task.action in ("create_zip", "extract_zip"):
        if p["output"] is not None:
            _plain_str(task, "output", p["output"])
    elif task.action in ("move_file", "copy_file"):
        _plain_str(task, "destination", p["destination"])
    elif task.action == "rename_file":
        name = _plain_str(task, "new_name", p["new_name"])
        if "/" in name or "\\" in name:
            raise _fail(task, "'new_name' must be a plain name, not a path.")


# -------------------------------------------------------------- references
def _target_items(task: Task) -> list:
    p = task.parameters
    if "target" in p:
        items = [p["target"]]
    elif "targets" in p:
        items = p["targets"]
    else:
        return []
    if not isinstance(items, list) or not items:
        raise _fail(task, "needs at least one target.")
    return items


def _check_references(task: Task, by_id: dict[str, Task]) -> bool:
    for key, value in task.parameters.items():       # a reference is only legal as a target
        if key not in ("target", "targets") and _has_ref(value):
            raise _fail(task, f"'{key}' can't point at another task.")
    items = _target_items(task)
    refs = [i for i in items if isinstance(i, dict) and "from_task" in i]

    if not refs:
        for item in items:
            if not (isinstance(item, dict) and len(item) == 1 and set(item) <= TARGET_KEYS
                    and all(isinstance(v, str) and v for v in item.values())):
                raise _fail(task, f"invalid target: {item!r}.")
        return False

    if task.action not in REFERENCE_ACTIONS:
        raise _fail(task, "can't use results of another task.")
    if len(items) != 1:
        raise _fail(task, "a reference must be the only target.")
    ref = refs[0]
    if set(ref) - REF_KEYS or "select" not in ref:
        raise _fail(task, "malformed reference.")
    select, source = ref["select"], by_id.get(ref["from_task"])
    if select not in SELECTS:
        raise _fail(task, f"unknown selection '{select}'.")
    if source is None or source.task_id not in task.dependencies:
        raise _fail(task, "a reference must point at a task it depends on.")

    if select == "created":
        if source.action not in CREATORS:
            raise _fail(task, "'created' must point at a create task.")
        if task.action == "edit_text_file" and source.action != "create_text_file":
            raise _fail(task, "a folder can't be edited as a text file.")
    elif source.action not in RESULT_PRODUCERS:
        raise _fail(task, f"'{select}' must point at a search or list task.")
    if task.action in SINGLE_TARGET_ACTIONS and select in MULTI_SELECTS:
        raise _fail(task, "works on one file, but this selects several.")

    excepted = ref.get("except_tasks", [])
    if select == "remaining":
        if not isinstance(excepted, list) or not excepted:
            raise _fail(task, "'remaining' must say what was already taken.")
    elif "except_tasks" in ref:
        raise _fail(task, "'except_tasks' only goes with 'remaining'.")
    for ex in excepted:
        if ex == source.task_id or ex not in by_id or ex not in task.dependencies:
            raise _fail(task, "'except_tasks' must be other tasks it depends on.")
    return True


# -------------------------------------------------------------------- risk
def _check_risk(task: Task, has_ref: bool) -> None:
    base = BASE_RISK[task.action]
    if _RISK_ORDER.index(task.risk_level) < _RISK_ORDER.index(base):
        raise _fail(task, f"risk can't be lower than '{base.value}'.")
    if task.risk_level in APPROVAL_RISKS and not task.approval_required:
        raise _fail(task, "high-risk tasks must require approval.")
    if has_ref and not task.approval_required:
        raise _fail(task, "tasks that act on earlier results must require approval.")


# -------------------------------------------------------------------- main
def validate_plan(plan: ExecutionPlan) -> list[str]:
    """Raise PlanningError if the plan is unsafe or malformed.
    Returns the order in which the executor must run the tasks."""
    tasks = plan.tasks
    if len(tasks) > MAX_TASKS:
        raise PlanningError(f"A plan can have at most {MAX_TASKS} tasks.")

    by_id: dict[str, Task] = {}
    for t in tasks:
        if not t.task_id.strip():
            raise PlanningError("A task has an empty id.")
        if t.task_id in by_id:
            raise PlanningError(f"Duplicate task id: {t.task_id}.")
        by_id[t.task_id] = t

    for t in tasks:
        if t.action not in SUPPORTED_ACTIONS:
            raise _fail(t, "unknown action.")
        if len(set(t.dependencies)) != len(t.dependencies):
            raise _fail(t, "lists a dependency twice.")
        for dep in t.dependencies:
            if dep == t.task_id:
                raise _fail(t, "depends on itself.")
            if dep not in by_id:
                raise _fail(t, f"depends on a task that doesn't exist: {dep}.")

    order = execution_order(tasks)          # raises on cycles
    for t in tasks:
        _check_params(t, by_id)
        _check_risk(t, _check_references(t, by_id))
    return order
