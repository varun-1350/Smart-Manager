from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from backend.execution.recovery import RecoveryReport
from backend.execution.report import ExecutionReport
from backend.execution.undo import UndoOutcome, describe_step
from backend.services.assistant import Turn
from backend.execution.prepare import Prepared
from backend.execution.answers import fmt_time
from backend.resolution.models import FolderChoice
from backend.resolution.models import NameClash

def _dump(model) -> dict:
    return model.model_dump(mode="json") if hasattr(model, "model_dump") else json.loads(model.json())


def report_to_dict(r: ExecutionReport) -> dict:
    return {
        "plan_id": r.plan_id,
        "status": r.status.value,
        "succeeded": r.succeeded,
        "partial": r.partial,
        "summary": r.summary(),
        "results": [_dump(x) for x in r.results],
        "outcomes": [o.to_dict() for o in r.outcomes],
        "warnings": list(r.warnings),
        "undo_available": bool(r.undo_steps()),
    }

def choice_to_dict(c: FolderChoice) -> dict:
    return {"name": c.name, "kind": c.kind, "message": c.message,
            "candidates": [{"index": i, "name": x.name, "path": x.path, "parent": x.parent,
                            "found_in": x.found_in, "match": x.match, "score": round(x.score, 2),
                            "modified_text": fmt_time(x.modified), "items": x.items,
                            "items_capped": x.items_capped}
                           for i, x in enumerate(c.candidates)]}


def preview_to_dict(p: Prepared) -> dict:
    return {
        "reads": [{"task_id": r.task_id, "action": r.action, "scope": r.scope,
                   "count": r.count, "truncated": r.truncated, "sample": r.sample,
                   "headline": r.headline, "lines": r.lines, "selection": r.selection}
                  for r in p.reads],
        "operations": [{"task_id": o.task_id, "action": o.action, "description": o.describe(),
                        "source": o.source, "destination": o.destination, "risk": o.risk,
                        "warnings": list(o.warnings)} for o in p.operations],
        "needs_approval": p.needs_approval,
        "notes": list(p.notes),
    }

def clash_to_dict(c: NameClash) -> dict:
    return {"count": c.count, "shown": c.shown, "message": c.message,
            "items": [{"source": x.source, "existing": x.existing,
                       "existing_is_dir": x.existing_is_dir,
                       "existing_size": x.existing_size,
                       "existing_modified": fmt_time(x.existing_modified),
                       "source_size": x.source_size,
                       "source_modified": fmt_time(x.source_modified),
                       "suggested_name": x.suggested_name} for x in c.clashes]}


def turn_to_dict(t: Turn) -> dict:
    return {"turn_id": t.turn_id, "kind": t.kind, "message": t.message, "digest": t.digest,
            **({"can_search_deeper": True} if t.can_search_deeper else {}),
            "report": report_to_dict(t.report) if t.report else None,
            "preview": (preview_to_dict(t.prepared)
                        if t.prepared is not None and t.kind == "needs_approval" else None),
            "choice": choice_to_dict(t.choice) if t.choice is not None else None,
            "clash": clash_to_dict(t.clash) if t.clash is not None else None}

def undo_outcomes_to_dict(outcomes: list[UndoOutcome]) -> list[dict]:
    return [{"description": describe_step(o.step), "status": o.status, "message": o.message}
            for o in outcomes]


def recovery_to_dict(rep: RecoveryReport) -> dict:
    return {
        "run_id": Path(rep.run_path).name,           # a name, never a full path
        "plan_id": rep.plan_id,
        "damaged": rep.damaged,
        "unknown": [asdict(s) for s in rep.unknown],
        "completed": rep.completed,
        "undo_preview": [describe_step(s) for s in rep.undo_steps],
    }
