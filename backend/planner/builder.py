from __future__ import annotations

import re
import uuid
from dataclasses import asdict, replace
from datetime import date
from pathlib import PureWindowsPath

from backend.nlp.result import Entities, NLPResult, NLPStatus
from backend.nlp.constraints import check_bulk_words, extract_constraints
from backend.schemas.plan import ExecutionPlan
from backend.schemas.task import RiskLevel, Task

from .actions import ACTIONS, APPROVAL_RISKS, SUPPORTED_ACTIONS
from .dates import build_date_filter
from .errors import PlanningError
from .references import (CONTEXT_ACTIONS, REFERENCE_ACTIONS, RESULT_PRODUCERS,
                         SINGLE_TARGET_ACTIONS, _last_producer, context_target,
                         ref_dependencies, resolve_reference, risk_for_reference)
from .validator import validate_plan

_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_KNOWN_EXT = re.compile(r"^\.[A-Za-z][A-Za-z0-9]{0,4}$")
QUERY_ACTIONS = frozenset({"search_files", "list_files", "file_info"})
READ_ACTIONS = frozenset({"file_info", "read_text_file"})


def _explicit_targets(e: Entities, include_texts: bool) -> list[dict]:
    """Files/folders the user named: paths, folder-qualified names, filenames, names."""
    groups = [("path", e.paths), ("relative", e.relpaths),
              ("filename", e.filenames), ("name", e.names)]
    if include_texts and not e.edit_op:      # text to write is data, never a target
        groups.append(("name", e.texts))
    out, seen = [], set()
    for kind, values in groups:
        for value in values:
            if value.casefold() not in seen:
                seen.add(value.casefold())
                out.append({kind: value})
    return out


def _plain_name(value: str, what: str) -> str:
    if "/" in value or "\\" in value:
        raise PlanningError(f"{what} must be a plain name, not a path: {value}")
    return value


def _qualify(targets: list[dict], locations: list[str]) -> list[dict]:
    """'Hello.txt in Archive' -> one folder-qualified target. The security layer resolves it."""
    if not locations:
        return targets
    if len(locations) > 1:
        raise PlanningError("I can only use one folder at a time.")
    base = locations[0].rstrip("\\/")
    out = []
    for target in targets:
        kind, value = next(iter(target.items()))
        if kind in ("path", "relative"):
            raise PlanningError("You gave a full path and also a folder. Please use one "
                                "or the other.")
        joined = base + "\\" + _plain_name(value, "The name")
        out.append({"path": joined} if _DRIVE.match(base) else {"relative": joined})
    return out


def _scope(e: Entities) -> dict | None:
    """'in Downloads' / 'in D:\\Work' / 'in Docs\\Sub' -> a folder reference the security
    layer resolves."""
    if len(e.locations) > 1:
        raise PlanningError("I can only use one folder at a time.")
    if not e.locations:
        return None
    value = e.locations[0]
    if _DRIVE.match(value):
        return {"path": value}
    if "/" in value or "\\" in value:
        return {"relative": value}
    return {"name": value}


def _creation_params(e: Entities, text_file: bool, scope: dict | None = None) -> dict:
    if e.paths:
        if scope:
            raise PlanningError("Give a full path, or a name plus a folder, not both.")
        path = e.paths[0]
        if text_file and not PureWindowsPath(path).suffix:
            path += ".txt"
        return {"path": path}
    candidates = [*e.filenames, *e.names, *e.texts]
    if not candidates:
        raise PlanningError("I need a name for what to create.")
    name = _plain_name(candidates[0], "The name")
    if text_file and "." not in name:
        name += ".txt"
    params: dict = {"name": name}
    if scope:
        params["parent"] = scope
    return params


def _final_name(new_name: str, target: dict) -> str:
    """The new name for a rename: a plain name, or a full path in the SAME folder as the
    source (reduced to its name). Moving a file is the 'move' action, never a rename."""
    if "/" in new_name or "\\" in new_name:
        source = target.get("path")
        if source is None or PureWindowsPath(new_name).parent != PureWindowsPath(source).parent:
            raise PlanningError("A rename can't move a file to another folder. Use 'move' "
                                "for that, or give just the new name.")
        new_name = PureWindowsPath(new_name).name
    if "from_task" not in target and len(target) == 1:
        suffix = PureWindowsPath(next(iter(target.values()))).suffix
        if _KNOWN_EXT.match(suffix) and not PureWindowsPath(new_name).suffix:
            new_name += suffix                 # keep the extension unless the user gave one
    return new_name


# ------------------------------------------------------------ questions about files
def _query_action(action: str, e: Entities, tasks: list[Task]) -> str:
    """A listing/question can be (a) its own source, (b) work on the results of an earlier
    step ('count them', 'show the largest three'), or (c) about one named file."""
    if action not in QUERY_ACTIONS:
        return action
    if e.previous:
        return "list_files"
    if action == "list_files" and e.deep:
        return "search_files"
    own = bool(e.filenames or e.paths or e.relpaths or e.names or e.texts
               or e.locations or e.file_types or e.dates)
    wants = bool(e.references or e.sort_by or e.limit or e.answer or e.details or e.order)
    if not own and wants and _last_producer(tasks, RESULT_PRODUCERS) is not None:
        return "refine_results"
    if action == "file_info" and not (e.filenames or e.paths or e.relpaths or e.names
                                      or e.references):
        return "list_files"          # "how many files are in Archive": a question about a folder
    if (action == "list_files" and e.details and not e.answer and not e.item_kind
            and (len(e.filenames) + len(e.paths) + len(e.relpaths)) == 1
            and not e.file_types and not e.limit):
        return "file_info"           # "show details of a.pdf": a question about that one file
    return action


def _listing_params(action: str, e: Entities, today: date) -> dict:
    date_filter = build_date_filter(e.dates, e.date_field, today) if e.dates else None
    scope = _scope(e)
    extra = {k: v for k, v in (("kind", e.item_kind), ("sort", e.order), ("limit", e.limit),
                               ("details", True if e.details else None),
                               ("answer", e.answer)) if v}
    if e.previous:
        extra["previous"] = True
    if e.filters.active():
        extra["filters"] = asdict(e.filters)
    if e.filters.shallow and action == "search_files":
        extra["recursive"] = False
    if action == "search_files":
        names = [*e.names, *e.texts]
        if not (e.filenames or names or e.file_types or date_filter or e.item_kind
                or e.order or e.limit):
            raise PlanningError("I need something to search for.")
        return {"filenames": e.filenames, "names": names, "file_types": e.file_types,
                "date_filter": date_filter, "scope": scope, **extra}
    targets = _explicit_targets(e, include_texts=True)
    if scope and targets:
        raise PlanningError("Name one folder to list.")
    if len(targets) > 1:
        raise PlanningError("I can list one folder at a time.")
    if targets and set(targets[0]) & {"filename", "relative"}:
        raise PlanningError("That's a file, not a folder. To see what is inside it, ask for "
                            "its contents.")
    # scope None = the app's default folder (read-only, so acceptable)
    return {"scope": scope or (targets[0] if targets else None), "file_types": e.file_types,
            "date_filter": date_filter, **extra}


def _refine_params(e: Entities, source: str) -> dict:
    params: dict = {"from_task": source}
    for key, value in (("kind", e.item_kind), ("sort", e.order), ("limit", e.limit),
                       ("answer", e.answer)):
        if value:
            params[key] = value
    if e.details or e.info or len(params) == 1:
        params["details"] = True
    return params


def _info_params(action: str, e: Entities, ref: dict | None, forced: list[dict] | None) -> dict:
    if ref is not None:
        raise PlanningError("To look at a file a search found, please name the file or make "
                            "it a separate request.")
    if forced is not None:
        targets = forced
    else:
        if e.file_types:
            raise PlanningError("I need a specific file or folder name for that.")
        targets = _qualify(_explicit_targets(e, include_texts=True), e.locations)
        if not targets:
            raise PlanningError("I need to know which file or folder.")
    if len(targets) != 1:
        raise PlanningError(f"This works on one file at a time, but I found {len(targets)}.")
    params: dict = {"target": targets[0]}
    if action == "file_info" and e.info:
        params["fields"] = list(e.info)
    return params


# --------------------------------------------- choosing files by description, in words
def _selects_by_description(e: Entities) -> bool:
    """Does the request say WHICH files, in words: a type, a date, 'files', 'the newest ... in X'?"""
    return bool(e.file_types or e.dates or e.item_kind or (e.sort_by and e.locations))


def _wants_implicit_search(action: str, e: Entities, tasks: list[Task]) -> bool:
    """True when the request describes files that no earlier step of THIS request has found.
    Then a search comes first. If an earlier search exists and no new folder or date is given,
    the old behaviour applies: the action uses that search's results."""
    if action not in REFERENCE_ACTIONS or e.references or not _selects_by_description(e):
        return False
    return _last_producer(tasks, RESULT_PRODUCERS) is None or bool(e.locations or e.dates)


def _implicit_search(action: str, e: Entities, tasks: list[Task], today: date):
    """'move all PDFs in Downloads to Archive' / 'open the newest PDF in Downloads'.
    Returns (search task, reference to its results, entities for the action itself)."""
    scope = _scope(e)
    if scope is None:
        raise PlanningError("Which folder should I look in? Name it, for example "
                            "'move all PDFs in Downloads to Archive'.")
    if e.sort_by:
        if e.limit is None:
            raise PlanningError("I can't tell how many files you mean. Say 'the largest PDF' "
                                "for one file, or name the files.")
        if e.limit > 1:
            raise PlanningError("Choosing several files by size or date isn't supported yet. "
                                "Ask for one ('the largest PDF') or name the files.")
        select = e.sort_by
    else:
        if action in SINGLE_TARGET_ACTIONS:
            raise PlanningError("That works on one file at a time. Say which one, for example "
                                "'the newest PDF', or name it.")
        if action == "move_to_recycle_bin" and not (e.file_types or e.dates or e.filters.keep or e.filters.condition):
            raise PlanningError("That would delete everything in the folder. Narrow it by file "
                                "type or date, for example 'delete all PDFs in Downloads'.")
        select = "all"
    kind = e.item_kind or ("file" if e.sort_by and not (e.file_types or e.dates) else None)
    params: dict = {"filenames": [], "names": [], "file_types": list(e.file_types),
                    "date_filter": (build_date_filter(e.dates, e.date_field, today)
                                    if e.dates else None),
                    "scope": scope}
    if kind:
        params["kind"] = kind
    if e.filters.active():
        params["filters"] = asdict(e.filters)
    if not e.deep:
        params["recursive"] = False        # top level only, unless asked for subfolders
    sid = f"t{len(tasks) + 1}"
    prev = tasks[-1].task_id if tasks else None
    search = Task(task_id=sid, action="search_files", parameters=params,
                  dependencies=[prev] if prev else [], risk_level=RiskLevel.LOW,
                  approval_required=False)
    clean = replace(e, locations=[], dates=[], date_field=None, file_types=[], item_kind=None,
                    sort_by=None, limit=None, order=None, recent=None, deep=False)
    return search, {"from_task": sid, "select": select}, clean


def _params(action: str, e: Entities, ref: dict | None = None, today: date | None = None,
            forced: list[dict] | None = None, source: str | None = None) -> dict:
    if action in ("search_files", "list_files"):
        return _listing_params(action, e, today or date.today())
    if action == "refine_results":
        return _refine_params(e, source)
    if action in READ_ACTIONS:
        return _info_params(action, e, ref, forced)

    if (e.references or e.sort_by) and ref is None and forced is None:
        raise PlanningError("Only actions on existing files can refer to earlier results "
                            "('the largest', 'the rest', 'it').")
    if e.dates:
        raise PlanningError("Date filters only work with searching and listing. Search "
                            "first, e.g. 'find PDFs older than 30 days, then delete them'.")
    scope = _scope(e)

    if action == "create_folder":
        return _creation_params(e, text_file=False, scope=scope)
    if action == "create_text_file":
        return _creation_params(e, text_file=True, scope=scope)
    if action in ("create_zip", "extract_zip"):
        targets = _explicit_targets(e, include_texts=False)
        if len(targets) != 1:
            raise PlanningError("Name one file or folder to archive.")
        return {"target": targets[0], "output": e.destination}

    # ---- actions on EXISTING files: need specific, named targets ----
    if ref is not None or forced is not None:
        if e.locations:
            raise PlanningError("A folder can't be combined with 'it', 'the largest' or "
                                "similar. Name the file and its folder, or use the reference alone.")
        targets = [ref] if ref is not None else forced
    else:
        if e.file_types:
            raise PlanningError("That refers to a kind of file (like 'all PDFs'). I need "
                                "specific file names; picking files by type isn't supported yet.")
        targets = _qualify(_explicit_targets(e, include_texts=(action != "edit_text_file")),
                           e.locations)
        if not targets:
            raise PlanningError("I need to know which file or folder.")
    if action in SINGLE_TARGET_ACTIONS and len(targets) != 1:
        raise PlanningError(f"This works on one file at a time, but I found {len(targets)}.")

    if action in ("open_file", "copy_path_to_clipboard"):
        return {"target": targets[0]}
    if action == "move_to_recycle_bin":
        return {"targets": targets}
    if action in ("move_file", "copy_file"):
        if not e.destination:
            raise PlanningError("I need the destination folder.")
        return {"targets": targets, "destination": e.destination}
    if action == "rename_file":
        if not e.new_name:
            raise PlanningError("I need the new name.")
        target = targets[0]
        return {"target": target, "new_name": _final_name(e.new_name, target)}
    if action == "edit_text_file":
        if e.edit_op == "append" and len(e.texts) == 1:
            return {"target": targets[0], "operation": "append", "text": e.texts[0]}
        if e.edit_op == "replace" and len(e.texts) == 2:
            return {"target": targets[0], "operation": "replace",
                    "old_text": e.texts[0], "new_text": e.texts[1]}
        raise PlanningError("I need one text to add, or an old and a new text (in quotes) "
                            "to replace.")
    raise PlanningError(f"Unsupported action: {action}")


def build_plan(nlp: NLPResult, request_id: str | None = None, today: date | None = None,
               subject: str | None = None) -> ExecutionPlan:
    """subject: the file the conversation remembers (a full path), for 'it' / 'that file'."""
    # Defense in depth: never trust that the caller checked.
    if nlp.status != NLPStatus.OK:
        raise PlanningError("Only fully understood requests can be planned.")

    today = today or date.today()      # one fixed "today" for the whole plan
    changes_existing = any(c.intent in ("MOVE", "COPY_FILE", "DELETE", "RENAME", "EDIT_TEXT_FILE")
                           for c in nlp.clauses)
    tasks: list[Task] = []
    for clause in nlp.clauses:
        if clause.status != NLPStatus.OK or clause.intent not in ACTIONS:
            raise PlanningError(f'"{clause.text}" can\'t be planned.')
        action, risk = ACTIONS[clause.intent]
        e = clause.entities
        pre: Task | None = None
        try:
            action = _query_action(action, e, tasks)
            if changes_existing and action in ("search_files", "list_files") and not e.previous:
                try:
                    check_bulk_words(extract_constraints(clause.text)[0], e)
                except ValueError as exc:
                    raise PlanningError(str(exc)) from exc
            if e.filters.keep and (len(nlp.clauses) != 1 or action != "move_to_recycle_bin"
                                   or e.references or e.sort_by or e.limit):
                raise PlanningError("Request duplicate cleanup separately with an explicit folder.")
            if (e.filters.content or (e.filters.duplicates and not e.filters.keep)) and (
                    len(nlp.clauses) != 1 or action not in ("list_files", "search_files")):
                raise PlanningError("Content and duplicate searches require a separate read-only request.")
            if e.previous and action in ("open_file", "move_file", "copy_file"):
                if not (e.sort_by or e.references) or tasks:
                    raise PlanningError("Please specify a file in the previous results.")
                tasks.append(Task(task_id="t1", action="list_files", dependencies=[],
                                  parameters={"scope": None, "file_types": [], "date_filter": None,
                                              "previous": True},
                                  risk_level=RiskLevel.LOW, approval_required=False))
            assert action in SUPPORTED_ACTIONS
            source = None
            if action == "refine_results":
                source = _last_producer(tasks, RESULT_PRODUCERS)[1].task_id
            ref = forced = None
            if action in CONTEXT_ACTIONS:
                explicit = _explicit_targets(e, include_texts=(action != "edit_text_file"))
                if explicit and (e.references or e.sort_by):
                    raise PlanningError("Name the file, or refer to an earlier result, but not both.")
                if not explicit and (e.references or e.sort_by or e.file_types
                                     or e.dates or e.item_kind):
                    forced = context_target(action, e, tasks, subject)
                    if (forced is None and len(tasks) == 1 and tasks[0].action == "open_file"
                            and e.references == ["it"] and not (e.sort_by or e.file_types)
                            and action == "move_file"):
                        forced = [tasks[0].parameters["target"]]
                    if forced is None:
                        if _wants_implicit_search(action, e, tasks):
                            if action in ("move_file", "copy_file", "move_to_recycle_bin"):
                                try:
                                    check_bulk_words(extract_constraints(clause.text)[0], e)
                                except ValueError as exc:
                                    raise PlanningError(str(exc)) from exc
                            pre, ref, e = _implicit_search(action, e, tasks, today)
                        elif e.references or e.sort_by or e.file_types:
                            ref = resolve_reference(action, e, tasks)
            params = _params(action, e, ref, today, forced, source)
            if e.filters.active() and pre is None and "filters" not in params:
                bounds = {"minimum": e.filters.minimum, "maximum": e.filters.maximum}
                if (action in ("move_file", "copy_file", "move_to_recycle_bin")
                        and not replace(e.filters, minimum=None, maximum=None, condition="").active()
                        and not ref and not forced and len(params["targets"]) == 1):
                    params["size_condition"] = bounds
                    if e.filters.condition:
                        params["condition"] = e.filters.condition
                else:
                    raise PlanningError("I can't apply that condition here. Please run a separate search.")
            if changes_existing and (e.filters.exclude_name or e.filters.exclude_type):
                (pre.parameters if pre is not None else params)["require_exclusion"] = True
        except PlanningError as exc:
            raise PlanningError(f'"{clause.text}": {exc}') from exc

        if pre is not None:
            tasks.append(pre)
        tid = f"t{len(tasks) + 1}"
        prev = tasks[-1].task_id if tasks else None
        deps = [prev] if prev else []              # sequential: a failure stops the rest
        approval = risk in APPROVAL_RISKS
        if source is not None:
            deps = list(dict.fromkeys([*deps, source]))
        if ref is not None:
            deps = list(dict.fromkeys([*deps, *ref_dependencies(ref)]))
            risk = risk_for_reference(risk, ref["select"])
            approval = True      # the user hasn't seen which file(s) this will hit
        if forced is not None and action not in READ_ACTIONS:
            approval = True      # the file came from conversation memory: show it first
        tasks.append(Task(
            task_id=tid,
            action=action,
            parameters=params,
            dependencies=deps,
            risk_level=risk,
            approval_required=approval,
        ))
    plan = ExecutionPlan(
        plan_id=uuid.uuid4().hex,
        request_id=request_id or uuid.uuid4().hex,
        tasks=tasks,
    )
    validate_plan(plan)      # last gate: nothing unvalidated leaves the planner
    return plan
