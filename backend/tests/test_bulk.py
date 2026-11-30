import os
import shutil
from datetime import date, datetime
from pathlib import Path

import pytest

from backend.execution.engine import Tools
from backend.nlp.confidence import Confidence
from backend.nlp.entity_extractor import extract_entities
from backend.nlp.intent_classifier import IntentClassifier, train_model
from backend.nlp.pipeline import analyze
from backend.nlp.result import ClauseResult, NLPResult, NLPStatus
from backend.nlp.training.train import load_training_data
from backend.planner.actions import APPROVAL_RISKS
from backend.planner.builder import build_plan
from backend.planner.errors import PlanningError
from backend.planner.validator import BASE_RISK, validate_plan
from backend.schemas.plan import ExecutionPlan
from backend.schemas.task import Task
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.tools.filesystem import files, system

TODAY = date(2026, 10, 28)


def ts(y, m, d):
    return datetime(y, m, d, 12).timestamp()


# ---------------------------------------------------------------- entities
def test_bulk_phrases_are_understood():
    e = extract_entities("move all PDFs in Downloads to Archive")
    assert (e.file_types, e.locations, e.destination, e.deep, e.item_kind) == (
        ["pdf"], ["Downloads"], "Archive", False, None)
    e = extract_entities("move all PDFs in Downloads including subfolders to Archive")
    assert (e.deep, e.item_kind, e.locations) == (True, None, ["Downloads"])
    assert extract_entities("move all PDFs in Downloads recursively to Archive").deep is True
    e = extract_entities("delete all files older than 30 days in Downloads")
    assert (e.item_kind, e.dates, e.locations) == ("file", ["older than 30 days"], ["Downloads"])
    e = extract_entities("copy the path of the newest PDF in Downloads")
    assert (e.sort_by, e.limit, e.file_types, e.locations) == ("newest", 1, ["pdf"], ["Downloads"])
    assert extract_entities("list folders in Downloads").deep is False


# ------------------------------------------------------------------ planner
def clause(intent, text):
    return ClauseResult(text=text, status=NLPStatus.OK, intent=intent, confidence=1.0,
                        margin=1.0, entities=extract_entities(text))


def plan_for(*clauses):
    nlp = NLPResult(original=" ".join(c.text for c in clauses), status=NLPStatus.OK,
                    clauses=list(clauses))
    return build_plan(nlp, today=TODAY)


def test_a_bulk_move_is_a_search_then_a_move():
    p = plan_for(clause("MOVE", "move all PDFs in Downloads to Archive"))
    t1, t2 = p.tasks
    assert (t1.task_id, t1.action, t1.approval_required) == ("t1", "search_files", False)
    assert t1.parameters == {"filenames": [], "names": [], "file_types": ["pdf"],
                             "date_filter": None, "scope": {"name": "Downloads"},
                             "recursive": False}
    assert t2.action == "move_file" and t2.dependencies == ["t1"]
    assert t2.parameters == {"targets": [{"from_task": "t1", "select": "all"}],
                             "destination": "Archive"}
    assert t2.approval_required is True and t2.risk_level.value == "high"


def test_including_subfolders_searches_deeper():
    t1 = plan_for(clause("MOVE", "move all PDFs in Downloads including subfolders to Archive")).tasks[0]
    assert "recursive" not in t1.parameters


def test_bulk_delete_by_age():
    t1, t2 = plan_for(clause("DELETE", "delete all files older than 30 days in Downloads")).tasks
    assert t1.parameters["date_filter"] == {"text": "older than 30 days", "start": None,
                                            "end": "2026-09-28", "field": "modified"}
    assert t1.parameters["kind"] == "file"
    assert t2.action == "move_to_recycle_bin" and t2.risk_level.value == "destructive"
    assert t2.approval_required is True


def test_picking_one_file_by_its_rank():
    p = plan_for(clause("OPEN", "open the newest PDF in Downloads"))
    assert p.tasks[1].parameters == {"target": {"from_task": "t1", "select": "newest"}}
    assert p.tasks[1].approval_required is True and p.tasks[1].risk_level.value == "medium"
    p = plan_for(clause("COPY_PATH_TO_CLIPBOARD", "copy the path of the largest file in Downloads"))
    assert p.tasks[0].parameters["kind"] == "file" and p.tasks[0].parameters["file_types"] == []
    assert p.tasks[1].parameters == {"target": {"from_task": "t1", "select": "largest"}}


@pytest.mark.parametrize("intent, text", [
    ("DELETE", "delete all PDFs"),                                     # no folder named
    ("MOVE", "move all PDFs to Archive"),                              # no folder named
    ("OPEN", "open the newest PDF"),
    ("DELETE", "delete all files in Downloads"),                       # would delete everything
    ("DELETE", "delete all folders in Downloads"),
    ("OPEN", "open all PDFs in Downloads"),                            # one file at a time
    ("COPY_PATH_TO_CLIPBOARD", "copy the path of all PDFs in Downloads"),
    ("DELETE", "delete the two largest PDFs in Downloads"),            # several by ranking
    ("MOVE", "move the largest PDFs in Downloads to Archive"),         # how many?
    ("MOVE", "move all PDFs in Downloads and in Documents to Archive"),  # two folders
    ("MOVE", "move all PDFs in Downloads"),                            # no destination
])
def test_unsafe_or_unclear_bulk_requests_are_refused(intent, text):
    with pytest.raises(PlanningError):
        plan_for(clause(intent, text))


def test_an_earlier_search_is_reused_when_no_new_folder_is_given():
    p = plan_for(clause("SEARCH", "find PDFs in Downloads"),
                 clause("MOVE", "move all PDFs to Archive"))
    assert [t.action for t in p.tasks] == ["search_files", "move_file"]
    assert p.tasks[1].parameters["targets"] == [{"from_task": "t1", "select": "all"}]


def test_a_new_folder_means_a_new_search_and_ids_stay_in_order():
    p = plan_for(clause("LIST", "list files in Archive"),
                 clause("MOVE", "move all PDFs in Downloads to Backup"))
    assert [(t.task_id, t.action) for t in p.tasks] == [
        ("t1", "list_files"), ("t2", "search_files"), ("t3", "move_file")]
    assert p.tasks[1].dependencies == ["t1"] and p.tasks[2].dependencies == ["t2"]
    assert p.tasks[2].parameters["targets"] == [{"from_task": "t2", "select": "all"}]


# ---------------------------------------------------------------- validator
SEARCH = {"filenames": [], "names": [], "file_types": ["pdf"], "date_filter": None,
          "scope": {"name": "Downloads"}}


def T(tid, action, params):
    risk = BASE_RISK[action]
    return Task(task_id=tid, action=action, parameters=params, risk_level=risk,
                approval_required=risk in APPROVAL_RISKS)


def test_the_recursive_option_is_validated():
    validate_plan(ExecutionPlan(plan_id="p", request_id="r",
                                tasks=[T("t1", "search_files", {**SEARCH, "recursive": False})]))
    for bad in ("no", 0, None):
        with pytest.raises(PlanningError):
            validate_plan(ExecutionPlan(plan_id="p", request_id="r",
                                        tasks=[T("t1", "search_files", {**SEARCH, "recursive": bad})]))
    with pytest.raises(PlanningError):           # list_files has no such option
        validate_plan(ExecutionPlan(plan_id="p", request_id="r", tasks=[
            T("t1", "list_files", {"scope": None, "file_types": [], "date_filter": None,
                                   "recursive": False})]))


# --------------------------------------------------------- whole conversations
class Fake:
    MAP = {"move": "MOVE", "delete": "DELETE", "open": "OPEN", "copy": "COPY_PATH_TO_CLIPBOARD"}

    def predict(self, text):
        return Confidence(self.MAP.get(text.split()[0].lower(), "UNSUPPORTED"), 0.95,
                          "UNSUPPORTED", 0.9)


class FakeClipboard:
    def __init__(self):
        self.text = None

    def set(self, text):
        self.text = text

    def get(self):
        return self.text


class Env:
    pass


@pytest.fixture
def env(tmp_path):
    base = tmp_path.resolve()
    e = Env()
    e.base, e.root = base, base / "Sandbox"
    e.inbox, e.archive, e.empty = e.root / "Inbox", e.root / "Archive", e.root / "Empty"
    for d in (e.inbox / "sub", e.archive, e.empty, base / "bin"):
        d.mkdir(parents=True)

    def put(path, size, when):
        path.write_bytes(b"x" * size)
        os.utime(path, (when, when))

    put(e.inbox / "a.pdf", 10, ts(2026, 10, 1))
    put(e.inbox / "b.pdf", 100, ts(2026, 10, 20))
    put(e.inbox / "old.pdf", 50, ts(2026, 8, 1))
    put(e.inbox / "photo.jpg", 7, ts(2026, 10, 5))
    put(e.inbox / "sub" / "c.pdf", 30, ts(2026, 10, 25))
    policy = PathPolicy(SecurityConfig(allowed_roots=(e.root,), protected_paths=(),
                                       default_scope=e.root))
    e.opened, e.clip = [], FakeClipboard()
    bin_dir = base / "bin"
    tools = Tools(
        open_path=lambda p: system.open_path(p, opener=e.opened.append),
        copy_path_to_clipboard=lambda p: system.copy_path_to_clipboard(p, clipboard=e.clip),
        move_to_recycle_bin=lambda p: files.move_to_recycle_bin(
            p, trash=lambda x: shutil.move(x, str(bin_dir / Path(x).name))))
    e.assistant = Assistant(Fake(), policy, journal_dir=base / "journal",
                            backup_dir=base / "bak", tools=tools, today=lambda: TODAY)
    return e


def ask(env, text):
    turn = env.assistant.handle(text)
    assert turn.kind == "needs_approval", turn.message
    return turn


def names(turn):
    return sorted(Path(o.source).name for o in turn.prepared.operations)


def test_move_all_pdfs_asks_first_and_moves_only_the_top_level(env):
    turn = ask(env, "move all PDFs in Inbox to Archive")
    assert names(turn) == ["a.pdf", "b.pdf", "old.pdf"] and "top level only" in turn.message
    assert (env.inbox / "a.pdf").exists()                      # nothing has moved yet
    done = env.assistant.approve(turn.turn_id, turn.digest)
    assert done.kind == "executed" and done.report.succeeded
    assert sorted(p.name for p in env.archive.iterdir()) == ["a.pdf", "b.pdf", "old.pdf"]
    assert (env.inbox / "photo.jpg").exists() and (env.inbox / "sub" / "c.pdf").exists()


def test_including_subfolders_goes_deeper(env):
    turn = ask(env, "move all PDFs in Inbox including subfolders to Archive")
    assert names(turn) == ["a.pdf", "b.pdf", "c.pdf", "old.pdf"]
    assert "top level only" not in turn.message


def test_bulk_delete_by_age_needs_approval_and_goes_to_the_recycle_bin(env):
    turn = ask(env, "delete all PDFs older than 30 days in Inbox")
    assert names(turn) == ["old.pdf"] and "DESTRUCTIVE" in turn.message
    assert env.assistant.approve(turn.turn_id, "0" * 64).kind == "error"
    assert (env.inbox / "old.pdf").exists()
    done = env.assistant.approve(turn.turn_id, turn.digest)
    assert done.report.succeeded and not (env.inbox / "old.pdf").exists()
    assert (env.base / "bin" / "old.pdf").exists() and (env.inbox / "a.pdf").exists()


def test_moving_every_file_leaves_the_folders_alone(env):
    turn = ask(env, "move all files in Inbox to Archive")
    assert names(turn) == ["a.pdf", "b.pdf", "old.pdf", "photo.jpg"]      # 'sub' is a folder


def test_picking_one_file_by_its_rank(env):
    turn = ask(env, "open the newest PDF in Inbox")
    assert names(turn) == ["b.pdf"]
    assert env.assistant.approve(turn.turn_id, turn.digest).report.succeeded
    assert env.opened == [str(env.inbox / "b.pdf")]
    turn = ask(env, "copy the path of the largest file in Inbox")
    assert names(turn) == ["b.pdf"]
    env.assistant.approve(turn.turn_id, turn.digest)
    assert env.clip.text == str(env.inbox / "b.pdf")


def test_a_tie_for_the_ranking_is_never_guessed(env):
    (env.inbox / "b2.pdf").write_bytes(b"x" * 100)
    turn = env.assistant.handle("copy the path of the largest file in Inbox")
    assert turn.kind == "blocked" and "tie" in turn.message


def test_no_match_and_cut_off_searches_are_refused(env, monkeypatch):
    turn = env.assistant.handle("move all PDFs in Empty to Archive")
    assert turn.kind == "blocked" and "No files matched" in turn.message
    monkeypatch.setattr("backend.tools.filesystem.scan.MAX_RESULTS", 2)
    turn = env.assistant.handle("move all PDFs in Inbox to Archive")
    assert turn.kind == "blocked" and "Too many" in turn.message


def test_too_many_changes_are_refused(env, monkeypatch):
    monkeypatch.setattr("backend.execution.prepare.MAX_OPERATIONS", 2)
    turn = env.assistant.handle("move all PDFs in Inbox to Archive")
    assert turn.kind == "blocked" and "Too many" in turn.message
    assert (env.inbox / "a.pdf").exists()


def test_one_name_clash_blocks_the_whole_move(env):
    (env.archive / "a.pdf").write_bytes(b"other")
    turn = env.assistant.handle("move all PDFs in Inbox to Archive")
    assert turn.kind == "name_clash" and turn.clash.count == 1
    assert env.assistant.resolve_clash(turn.turn_id, "cancel").kind == "rejected"
    assert (env.inbox / "b.pdf").exists() and (env.archive / "a.pdf").read_bytes() == b"other"


def test_files_appearing_after_the_preview_invalidate_the_approval(env):
    turn = ask(env, "move all PDFs in Inbox to Archive")
    (env.inbox / "new.pdf").write_bytes(b"x")
    result = env.assistant.approve(turn.turn_id, turn.digest)
    assert result.kind == "error" and "changed" in result.message
    assert (env.inbox / "a.pdf").exists()


def test_a_bulk_move_can_be_undone(env):
    turn = ask(env, "move all PDFs in Inbox to Archive")
    env.assistant.approve(turn.turn_id, turn.digest)
    outcomes = env.assistant.undo_last(confirmed=True)
    assert len(outcomes) == 3 and all(o.status == "undone" for o in outcomes)
    assert (env.inbox / "a.pdf").exists() and not any(env.archive.iterdir())


@pytest.mark.parametrize("text", [
    "delete all PDFs", "delete all files in Inbox", "open all PDFs in Inbox",
    "delete the two largest PDFs in Inbox",
])
def test_unsafe_bulk_requests_never_reach_approval(env, text):
    assert env.assistant.handle(text).kind == "error"
    assert (env.inbox / "a.pdf").exists() and (env.inbox / "b.pdf").exists()


# --------------------------------------- the real model on the new phrases
@pytest.fixture(scope="module")
def clf():
    texts, labels = load_training_data()
    return IntentClassifier(train_model(texts, labels))


@pytest.mark.parametrize("text", [
    "move all PDFs in Downloads to Archive",
    "delete all PDFs older than 30 days in Downloads",
    "open the newest PDF in Downloads",
    "copy the path of the largest file in Downloads",
    "move all files in Downloads to Archive",
])
def test_the_real_model_understands_bulk_requests(clf, text):
    # If one fails, add the phrasing to training/manual_intents.json and retrain.
    assert analyze(text, clf).status == NLPStatus.OK


def test_a_negated_bulk_delete_is_never_approved(clf):
    assert analyze("Don't delete all PDFs in Downloads", clf).status != NLPStatus.OK