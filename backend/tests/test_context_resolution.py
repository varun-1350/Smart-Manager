import os
import shutil
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.execution.engine import Tools
from backend.nlp.confidence import Confidence
from backend.nlp.entity_extractor import extract_entities, mask_entities
from backend.nlp.intent_classifier import IntentClassifier, train_model
from backend.nlp.pipeline import analyze, normalize_text
from backend.nlp.result import ClauseResult, NLPResult, NLPStatus
from backend.nlp.training.train import load_training_data
from backend.planner.builder import build_plan
from backend.planner.errors import PlanningError
from backend.security.config import SecurityConfig
from backend.security.errors import SecurityError
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.services.context import SessionContext
from backend.tools.filesystem import files, system
from backend.tools.filesystem.scan import scan


class Fake:
    """Picks the intent from the first word, so these tests exercise the wiring, not the ML."""
    MAP = {"find": "SEARCH", "list": "LIST", "open": "OPEN", "move": "MOVE",
           "delete": "DELETE", "rename": "RENAME", "write": "EDIT_TEXT_FILE",
           "add": "EDIT_TEXT_FILE", "append": "EDIT_TEXT_FILE", "copy": "COPY_PATH_TO_CLIPBOARD"}

    def predict(self, text):
        first = text.split()[0].lower()
        if first in ("create", "make"):
            intent = "CREATE_TEXT_FILE" if "text file" in text.lower() else "CREATE_FOLDER"
        else:
            intent = self.MAP.get(first, "UNSUPPORTED")
        return Confidence(intent, 0.95, "UNSUPPORTED", 0.9)


# ------------------------------------------------------------------ entities
def test_folder_qualified_names():
    e = extract_entities(r"open Archive\Hello.txt")
    assert e.relpaths == [r"Archive\Hello.txt"] and e.filenames == []
    e = extract_entities("write 'hii' in Archive/Hello.txt")
    assert e.relpaths == ["Archive/Hello.txt"] and e.texts == ["hii"] and e.locations == []


def test_file_in_a_folder_keeps_both_parts():
    e = extract_entities("write hii in Hello.txt in Archive")
    assert (e.texts, e.filenames, e.locations, e.edit_op) == (
        ["hii"], ["Hello.txt"], ["Archive"], "append")


def test_unquoted_text_needs_a_clear_file_at_the_end():
    assert extract_entities("append hello to that file").texts == ["hello"]
    assert extract_entities("write hii in it").references == ["it"]
    assert extract_entities("add notes.pdf to Archive").texts == []
    assert extract_entities("write me a poem").texts == []


def test_unquoted_text_is_hidden_from_the_classifier():
    a = " ".join(mask_entities("write hii in Hello.txt").split())
    b = " ".join(mask_entities("write 'hii' in Hello.txt").split())
    assert a == b


@pytest.mark.parametrize("text", ["open the file i just created", "open the last file",
                                  "open this file", "open that file"])
def test_remembered_file_references(text):
    assert extract_entities(text).references == ["that file"]


def test_files_versus_folders_and_recent():
    assert extract_entities("list files in Archive").item_kind == "file"
    assert extract_entities("list folders in Archive").item_kind == "folder"
    assert extract_entities("list files and folders in Archive").item_kind is None
    e = extract_entities("list all recently created files")
    assert (e.item_kind, e.recent) == ("file", "created")
    assert extract_entities("show recent files").recent == "modified"


def test_rename_in_a_folder_and_with_full_paths():
    e = extract_entities("rename Hello.txt in Archive to Welcome.txt")
    assert (e.filenames, e.locations, e.new_name) == (["Hello.txt"], ["Archive"], "Welcome.txt")
    e = extract_entities(r"rename D:\SmartManagerTest\Archive\Hello.txt to Welcome.txt")
    assert e.paths == [r"D:\SmartManagerTest\Archive\Hello.txt"]
    assert e.new_name == "Welcome.txt" and e.filenames == []


def test_a_dangling_preposition_is_dropped():
    assert normalize_text("rename a.txt to b.txt in") == "rename a.txt to b.txt"
    assert normalize_text("move it to") == "move it"


def test_a_remembered_file_counts_as_a_target_only_when_there_is_one():
    assert analyze("write hii in it", Fake()).status == NLPStatus.NEEDS_CLARIFICATION
    assert analyze("write hii in it", Fake(), has_subject=True).status == NLPStatus.OK


# ------------------------------------------------------------------- planner
SUBJECT = r"D:\Work\Archive\Hello.txt"


def clause(intent, text):
    return ClauseResult(text=text, status=NLPStatus.OK, intent=intent, confidence=1.0,
                        margin=1.0, entities=extract_entities(text))


def plan_for(*clauses, subject=None):
    nlp = NLPResult(original=" ".join(c.text for c in clauses), status=NLPStatus.OK,
                    clauses=list(clauses))
    return build_plan(nlp, today=date(2026, 10, 28), subject=subject)


def test_it_resolves_to_the_remembered_file_and_still_needs_approval():
    t = plan_for(clause("EDIT_TEXT_FILE", "write hii in it"), subject=SUBJECT).tasks[0]
    assert t.parameters == {"target": {"path": SUBJECT}, "operation": "append", "text": "hii"}
    t = plan_for(clause("OPEN", "open that file"), subject=SUBJECT).tasks[0]
    assert t.parameters == {"target": {"path": SUBJECT}} and t.approval_required is True
    t = plan_for(clause("DELETE", "delete it"), subject=SUBJECT).tasks[0]
    assert t.risk_level.value == "destructive" and t.approval_required
    assert t.parameters == {"targets": [{"path": SUBJECT}]}


def test_no_remembered_file_means_no_guessing():
    for intent, text in (("EDIT_TEXT_FILE", "write hii in it"), ("OPEN", "open that file"),
                         ("DELETE", "delete it")):
        with pytest.raises(PlanningError):
            plan_for(clause(intent, text))
    with pytest.raises(PlanningError):                      # sizes are never taken from memory
        plan_for(clause("OPEN", "open the largest"), subject=SUBJECT)


def test_an_earlier_step_beats_memory():
    p = plan_for(clause("CREATE_TEXT_FILE", "create a text file named todo.txt"),
                 clause("EDIT_TEXT_FILE", "write hii in it"), subject=SUBJECT)
    assert p.tasks[1].parameters["target"] == {"from_task": "t1", "select": "created"}


def test_file_and_folder_are_combined_into_one_target():
    t = plan_for(clause("EDIT_TEXT_FILE", "write hii in Hello.txt in Archive")).tasks[0]
    assert t.parameters["target"] == {"relative": r"Archive\Hello.txt"}
    t = plan_for(clause("DELETE", "delete report.pdf in Downloads")).tasks[0]
    assert t.parameters == {"targets": [{"relative": r"Downloads\report.pdf"}]}
    t = plan_for(clause("MOVE", "move report.pdf from Downloads to Archive")).tasks[0]
    assert t.parameters == {"targets": [{"relative": r"Downloads\report.pdf"}],
                            "destination": "Archive"}
    t = plan_for(clause("OPEN", r"open report.pdf in D:\Work")).tasks[0]
    assert t.parameters == {"target": {"path": r"D:\Work\report.pdf"}}


def test_two_folders_or_a_path_plus_a_folder_are_refused():
    with pytest.raises(PlanningError):
        plan_for(clause("DELETE", "delete report.pdf in Downloads and in Documents"))
    with pytest.raises(PlanningError):
        plan_for(clause("OPEN", r"open D:\Work\a.txt in Downloads"))


def test_rename_keeps_the_extension_and_never_moves():
    def new_name(text):
        return plan_for(clause("RENAME", text)).tasks[0].parameters["new_name"]

    assert new_name("rename a.pdf to b") == "b.pdf"
    assert new_name("rename a.pdf to b.docx") == "b.docx"
    assert new_name(r"rename D:\x\a.txt to D:\x\b.txt") == "b.txt"        # same folder: fine
    assert new_name("rename Hello.txt in Archive to Welcome.txt") == "Welcome.txt"
    t = plan_for(clause("RENAME", "rename Hello.txt in Archive to Welcome.txt")).tasks[0]
    assert t.parameters["target"] == {"relative": r"Archive\Hello.txt"}
    with pytest.raises(PlanningError):
        plan_for(clause("RENAME", r"rename D:\x\a.txt to D:\y\b.txt"))   # that would be a move
    with pytest.raises(PlanningError):
        plan_for(clause("RENAME", r"rename a.txt to D:\x\b.txt"))


def test_listing_files_only_and_recent_first():
    t = plan_for(clause("LIST", "list all recently created files in Archive")).tasks[0]
    assert t.parameters["kind"] == "file" and t.parameters["sort"] == "created_desc"
    assert t.parameters["scope"] == {"name": "Archive"}
    t = plan_for(clause("LIST", "list folders in Archive")).tasks[0]
    assert t.parameters["kind"] == "folder" and "sort" not in t.parameters
    t = plan_for(clause("LIST", "list files and folders in Archive")).tasks[0]
    assert "kind" not in t.parameters


# ------------------------------------------------------------------ security
def make_policy(root: Path, recent=()):
    cfg = SecurityConfig(allowed_roots=(root,), protected_paths=(), default_scope=root)
    return PathPolicy(cfg, recent_provider=lambda: list(recent))


def test_relative_paths_resolve_through_a_folder_name(tmp_path):
    root = tmp_path.resolve() / "Sandbox"
    (root / "Archive" / "sub").mkdir(parents=True)
    f = root / "Archive" / "sub" / "a.txt"
    f.write_text("x")
    policy = make_policy(root)
    assert policy.resolve_existing({"relative": r"Archive\sub\a.txt"}, mutating=True) == f
    assert policy.resolve_existing({"relative": "Archive/sub/a.txt"}, mutating=False) == f
    assert policy.resolve_folder({"relative": "Archive/sub"}) == f.parent
    for bad in (r"..\x.txt", r"Archive\..\..\x.txt", r"C:\Windows\x.txt", r"\Windows\x.txt",
                "", "NoSuchFolder/a.txt"):
        with pytest.raises(SecurityError):
            policy.resolve_existing({"relative": bad}, mutating=False)


def test_bare_names_can_use_recent_files_but_each_one_is_checked(tmp_path):
    base = tmp_path.resolve()
    root = base / "Sandbox"
    (root / "Archive").mkdir(parents=True)
    f = root / "Archive" / "Hello.txt"
    f.write_text("x")
    (base / "Outside").mkdir()
    (base / "Outside" / "Secret.txt").write_text("x")
    policy = make_policy(root, recent=[str(f), str(base / "Outside" / "Secret.txt"),
                                       str(root / "Archive" / "Gone.txt")])
    assert policy.resolve_existing({"filename": "Hello.txt"}, mutating=False) == f
    for name in ("Secret.txt", "Gone.txt"):          # outside the allowed folders / deleted
        with pytest.raises(SecurityError, match="can't find"):
            policy.resolve_existing({"filename": name}, mutating=False)


def test_the_same_name_in_two_places_is_never_guessed(tmp_path):
    root = tmp_path.resolve() / "Sandbox"
    for folder in ("Archive", "Backup"):
        (root / folder).mkdir(parents=True)
        (root / folder / "Hello.txt").write_text("x")
    policy = make_policy(root, recent=[str(root / "Archive" / "Hello.txt"),
                                       str(root / "Backup" / "Hello.txt")])
    with pytest.raises(SecurityError, match="which one"):
        policy.resolve_existing({"filename": "Hello.txt"}, mutating=False)


def test_a_typo_gets_a_suggestion(tmp_path):
    root = tmp_path.resolve() / "Sandbox"
    (root / "Archive").mkdir(parents=True)
    with pytest.raises(SecurityError, match="Did you mean: Archive"):
        make_policy(root).resolve_folder({"name": "Archives"})


def test_a_broken_memory_provider_does_not_break_lookups(tmp_path):
    root = tmp_path.resolve() / "Sandbox"
    root.mkdir()
    (root / "a.txt").write_text("x")

    def boom():
        raise RuntimeError("memory failed")

    policy = PathPolicy(SecurityConfig(allowed_roots=(root,), protected_paths=(),
                                       default_scope=root), recent_provider=boom)
    assert policy.resolve_existing({"filename": "a.txt"}, mutating=False) == root / "a.txt"


# ---------------------------------------------------------------------- scan
def test_scan_files_only_folders_only_and_newest_first(tmp_path):
    root = tmp_path.resolve()
    (root / "ZZfolder").mkdir()
    for name, stamp in (("a_old.txt", 1_000_000_000), ("b_new.txt", 1_700_000_000)):
        (root / name).write_text("x")
        os.utime(root / name, (stamp, stamp))

    def names(**kw):
        return [i.name for i in scan(root, recursive=False, **kw).items]

    assert set(names(kind="file")) == {"a_old.txt", "b_new.txt"}
    assert names(kind="folder") == ["ZZfolder"]
    assert set(names()) == {"a_old.txt", "b_new.txt", "ZZfolder"}
    assert names(kind="file", sort="modified_desc") == ["b_new.txt", "a_old.txt"]
    assert len(names(kind="file", sort="created_desc")) == 2


# ------------------------------------------------------------ session memory
def listing(*paths, count=None, truncated=False):
    return SimpleNamespace(status="success", output={
        "count": len(paths) if count is None else count, "scope": "x",
        "truncated": truncated, "sample": list(paths)})


def done(action, **output):
    return SimpleNamespace(status="done", action=action, output=output)


def report(results=(), outcomes=()):
    return SimpleNamespace(results=list(results), outcomes=list(outcomes))


def test_a_created_file_becomes_the_subject():
    c = SessionContext()
    c.note_report(report(outcomes=[done("create_text_file", path=r"D:\W\A\Hello.txt")]))
    assert c.subject() == r"D:\W\A\Hello.txt" and c.paths() == [r"D:\W\A\Hello.txt"]


def test_rename_and_move_keep_the_memory_current():
    c = SessionContext()
    c.note_report(report(outcomes=[done("create_text_file", path=r"D:\W\A\Hello.txt")]))
    c.note_report(report(outcomes=[done("rename_file", source=r"D:\W\A\Hello.txt",
                                        destination=r"D:\W\A\Welcome.txt")]))
    assert c.subject() == r"D:\W\A\Welcome.txt" and c.paths() == [r"D:\W\A\Welcome.txt"]
    c.note_report(report(outcomes=[done("move_file", source=r"D:\W\A\Welcome.txt",
                                        destination=r"D:\W\B\Welcome.txt")]))
    assert c.subject() == r"D:\W\B\Welcome.txt"


def test_deleting_forgets_the_file_and_everything_inside_a_folder():
    c = SessionContext()
    c.note_report(report(outcomes=[done("create_folder", path=r"D:\W\Reports")]))
    c.note_report(report(results=[listing(r"D:\W\Reports\a.txt", r"D:\W\Reports\b.txt")]))
    c.note_report(report(outcomes=[done("move_to_recycle_bin", path=r"D:\W\Reports")]))
    assert c.paths() == [] and c.subject() is None


def test_two_new_files_make_it_ambiguous():
    c = SessionContext()
    c.note_report(report(outcomes=[done("create_text_file", path=r"D:\W\a.txt"),
                                   done("create_text_file", path=r"D:\W\b.txt")]))
    assert c.subject() is None and len(c.paths()) == 2


def test_a_single_search_result_can_be_called_it_but_a_long_list_cannot():
    c = SessionContext()
    c.note_report(report(results=[listing(r"D:\W\a.pdf")]))
    assert c.subject() == r"D:\W\a.pdf"
    c = SessionContext()
    c.note_report(report(results=[listing(r"D:\W\a.pdf", r"D:\W\b.pdf")]))
    assert c.subject() is None and len(c.paths()) == 2
    c = SessionContext()
    c.note_report(report(results=[listing(r"D:\W\a.pdf", truncated=True, count=500)]))
    assert c.paths() == []                             # a cut-off list isn't trustworthy


def test_failed_steps_are_not_remembered():
    c = SessionContext()
    c.note_report(report(outcomes=[SimpleNamespace(status="failed", action="create_text_file",
                                                   output={"path": r"D:\W\x.txt"})]))
    assert c.paths() == [] and c.subject() is None


def test_memory_expires_and_can_be_cleared():
    now = [0.0]
    c = SessionContext(ttl_seconds=10, clock=lambda: now[0])
    c.note_report(report(outcomes=[done("create_folder", path=r"D:\W\x")]))
    now[0] = 5
    assert c.subject() == r"D:\W\x"
    now[0] = 11
    assert c.subject() is None and c.paths() == []
    now[0] = 12
    c.note_report(report(outcomes=[done("create_folder", path=r"D:\W\y")]))
    c.clear()
    assert c.paths() == []


# ------------------------------------------------- whole conversations
class Env:
    pass


@pytest.fixture
def env(tmp_path):
    base = tmp_path.resolve()
    e = Env()
    e.root = base / "Sandbox"
    e.archive, e.backup = e.root / "Archive", e.root / "Backup"
    for d in (e.archive, e.backup, base / "bin"):
        d.mkdir(parents=True)
    policy = PathPolicy(SecurityConfig(allowed_roots=(e.root,), protected_paths=(),
                                       default_scope=e.root))
    bin_dir = base / "bin"
    tools = Tools(
        move_to_recycle_bin=lambda p: files.move_to_recycle_bin(
            p, trash=lambda x: shutil.move(x, str(bin_dir / Path(x).name))),
        open_path=lambda p: system.open_path(p, opener=lambda x: None))
    e.assistant = Assistant(Fake(), policy, journal_dir=base / "journal",
                            backup_dir=base / "bak", tools=tools,
                            today=lambda: date(2026, 10, 28))
    return e


def go(env, text):
    turn = env.assistant.handle(text)
    if turn.kind == "needs_approval":
        turn = env.assistant.approve(turn.turn_id, turn.digest)
    return turn


def run_ok(env, text):
    turn = go(env, text)
    assert turn.kind == "executed", turn.message
    assert turn.report.succeeded, turn.message
    return turn


def test_the_conversation_from_the_bug_report(env):
    run_ok(env, "create a new text file in Archive named Hello.txt")
    target = env.archive / "Hello.txt"
    assert target.exists()
    run_ok(env, "write hii in Hello.txt")
    assert target.read_bytes() == b"hii\n"
    run_ok(env, "append hello to that file")
    run_ok(env, "write bye in Hello.txt in Archive")
    run_ok(env, "write more in Archive/Hello.txt")
    assert target.read_bytes() == b"hii\nhello\nbye\nmore\n"


def test_it_means_the_file_just_created_and_the_path_is_shown_first(env):
    run_ok(env, "create a new text file in Archive named Hello.txt")
    turn = env.assistant.handle("write hii in it")
    assert turn.kind == "needs_approval"
    assert str(env.archive / "Hello.txt") in turn.message
    env.assistant.reject(turn.turn_id)
    assert (env.archive / "Hello.txt").read_bytes() == b""          # nothing happened


def test_two_files_with_the_same_name_are_never_guessed(env):
    (env.archive / "Hello.txt").write_text("a")
    (env.backup / "Hello.txt").write_text("b")
    run_ok(env, "find files named Hello")            # the search makes both "recent"
    turn = env.assistant.handle("write hii in Hello.txt")
    assert turn.kind == "blocked" and "more than one" in turn.message
    assert (env.archive / "Hello.txt").read_text() == "a"
    run_ok(env, "write hii in Hello.txt in Archive")
    assert (env.archive / "Hello.txt").read_text() == "a\nhii\n"
    assert (env.backup / "Hello.txt").read_text() == "b"


def test_memory_does_not_outlive_the_file(env):
    run_ok(env, "create a new text file in Archive named Hello.txt")
    run_ok(env, "delete it")
    assert not (env.archive / "Hello.txt").exists()
    assert env.assistant.context.subject() is None
    assert env.assistant.handle("write hii in it").kind == "clarify"
    turn = env.assistant.handle("write hii in Hello.txt")
    assert turn.kind == "blocked" and "can't find" in turn.message


def test_rename_in_a_folder_updates_what_it_means(env):
    run_ok(env, "create a new text file in Archive named Hello.txt")
    run_ok(env, "rename Hello.txt in Archive to Welcome.txt")
    assert (env.archive / "Welcome.txt").exists() and not (env.archive / "Hello.txt").exists()
    assert env.assistant.context.subject() == str(env.archive / "Welcome.txt")
    run_ok(env, "write hi in it")
    assert (env.archive / "Welcome.txt").read_text() == "hi\n"


def test_rename_keeps_the_extension_and_never_overwrites(env):
    (env.archive / "a.txt").write_text("a")
    (env.archive / "b.txt").write_text("b")
    turn = env.assistant.handle("rename a.txt in Archive to b.txt")
    assert turn.kind == "blocked" and "already exists" in turn.message
    assert (env.archive / "a.txt").read_text() == "a" and (env.archive / "b.txt").read_text() == "b"
    run_ok(env, "rename a.txt in Archive to c")
    assert (env.archive / "c.txt").exists() and not (env.archive / "a.txt").exists()


def test_a_typo_in_a_folder_name_is_helpful_and_safe(env):
    turn = env.assistant.handle("list files in Archives")
    assert turn.kind == "blocked" and "Did you mean: Archive" in turn.message


def test_listing_files_versus_folders(env):
    (env.archive / "a.pdf").write_bytes(b"x")
    (env.archive / "ZZfolder").mkdir()
    msg = run_ok(env, "list files in Archive").message
    assert "a.pdf" in msg and "ZZfolder" not in msg
    msg = run_ok(env, "list folders in Archive").message
    assert "ZZfolder" in msg and "a.pdf" not in msg
    msg = run_ok(env, "list everything in Archive").message
    assert "a.pdf" in msg and "ZZfolder" in msg
    (env.archive / "b.pdf").write_bytes(b"x")
    msg = run_ok(env, "list all recently created files in Archive").message
    assert "a.pdf" in msg and "b.pdf" in msg and "ZZfolder" not in msg


def test_a_compound_request_still_needs_approval_for_the_risky_step(env):
    (env.archive / "a.pdf").write_bytes(b"x" * 10)
    (env.archive / "b.pdf").write_bytes(b"x" * 99)
    turn = env.assistant.handle("list all files in Archive and open the largest")
    assert turn.kind == "needs_approval" and "b.pdf" in turn.message


# ------------------------------------- the real model on the reported phrases
@pytest.fixture(scope="module")
def clf():
    texts, labels = load_training_data()
    return IntentClassifier(train_model(texts, labels))


@pytest.mark.parametrize("text", [
    "write hii in Hello.txt",
    "Write hii in Hello.txt in Archive",
    "write 'hii' in Archive/Hello.txt",
    "append hello to that file",
    "rename Hello.txt in Archive to Welcome.txt",
    r"rename D:\SmartManagerTest\Archive\Hello.txt to Welcome.txt",
    "rename a.pdf to b.pdf",
    "list all recently created files",
    "open the file I just created",
])
def test_the_real_model_understands_the_reported_phrases(clf, text):
    # If one fails, add the phrasing to training/manual_intents.json and retrain.
    assert analyze(text, clf, has_subject=True).status == NLPStatus.OK

def test_an_edit_approval_only_covers_the_file_you_were_shown(env):
    run_ok(env, "create a new text file in Archive named Hello.txt")
    turn = env.assistant.handle("write bye in Hello.txt in Archive")
    assert turn.kind == "needs_approval"
    (env.archive / "Hello.txt").write_bytes(b"changed behind your back")
    result = env.assistant.approve(turn.turn_id, turn.digest)
    assert result.kind == "error" and "changed" in result.message
    assert (env.archive / "Hello.txt").read_bytes() == b"changed behind your back"