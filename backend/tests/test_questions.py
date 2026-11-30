import os
from datetime import date, datetime
from pathlib import Path

import pytest

from backend.execution.answers import (AnswerError, build_answer, build_info, fmt_time,
                                       human_size)
from backend.nlp.confidence import Confidence
from backend.nlp.entity_extractor import extract_entities
from backend.nlp.negation import negated_intents
from backend.nlp.pipeline import analyze, split_clauses
from backend.nlp.result import ClauseResult, NLPResult, NLPStatus
from backend.planner.actions import APPROVAL_RISKS
from backend.planner.builder import build_plan
from backend.planner.errors import PlanningError
from backend.planner.validator import BASE_RISK, validate_plan
from backend.schemas.plan import ExecutionPlan
from backend.schemas.task import Task
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.security.readrules import is_sensitive_name, read_problems
from backend.services.assistant import Assistant
from backend.storage.db import Database
from backend.storage.history import HistoryStore
from backend.storage.settings import SettingsStore
from backend.tools.filesystem.common import ToolError
from backend.tools.filesystem.readtext import read_text
from backend.tools.filesystem.scan import FileInfo


class Fake:
    """Picks the intent from the wording, so these tests exercise the wiring, not the ML."""

    def predict(self, text):
        t = text.lower()
        first = t.split()[0]
        if "content" in t or first == "read":
            intent = "READ_TEXT_FILE"
        elif first in ("how", "what", "count", "when"):
            intent = "FILE_INFO"
        elif first in ("list", "show", "sort"):
            intent = "LIST"
        elif first == "find":
            intent = "SEARCH"
        elif first == "write":
            intent = "EDIT_TEXT_FILE"
        elif first == "open":
            intent = "OPEN"
        else:
            intent = "UNSUPPORTED"
        return Confidence(intent, 0.95, "UNSUPPORTED", 0.9)


# ---------------------------------------------------------------- entities
def test_counting_and_kinds():
    e = extract_entities("how many files are in Archive")
    assert (e.answer, e.item_kind, e.locations) == ("count", "file", ["Archive"])
    e = extract_entities("how many folders are in Archive")
    assert (e.answer, e.item_kind) == ("count", "folder")
    assert extract_entities("count them").answer == "count"
    assert extract_entities("what is the total size of all files in Archive").answer == "total_size"
    assert extract_entities("how much space do PDFs take in Archive").answer == "total_size"
    assert extract_entities("write hello to notes.txt").answer is None


def test_info_fields():
    assert extract_entities("what is the size of a.pdf").info == ["size"]
    assert extract_entities("how big is it").info == ["size"]
    assert extract_entities("when was a.pdf last modified").info == ["modified"]
    assert extract_entities("when was a.pdf created").info == ["created"]
    assert extract_entities("what type of file is a.pdf").info == ["type"]
    assert extract_entities("when was a.pdf").info == ["created", "modified"]
    assert extract_entities("open a.pdf").info == []


def test_limits_and_order():
    e = extract_entities("find the five largest files in Downloads")
    assert (e.limit, e.order, e.item_kind, e.locations) == (5, "size_desc", "file", ["Downloads"])
    e = extract_entities("find the largest file in Downloads")
    assert (e.limit, e.order, e.item_kind) == (1, "size_desc", None)
    e = extract_entities("show the largest three")
    assert (e.limit, e.order) == (3, "size_desc")
    e = extract_entities("list the 10 newest files in Archive")
    assert (e.limit, e.order) == (10, "modified_desc")
    e = extract_entities("show the top 3 smallest files")
    assert (e.limit, e.order) == (3, "size_asc")
    e = extract_entities("list the largest files in Archive")
    assert (e.limit, e.order) == (None, "size_desc")                  # plural: all, sorted
    e = extract_entities("list the largest first")
    assert (e.limit, e.order) == (None, "size_desc")


def test_sort_by():
    assert extract_entities("list files in Archive sorted by size").order == "size_desc"
    assert extract_entities("sort them by name").order == "name_asc"
    assert extract_entities("sort them by date").order == "modified_desc"
    assert extract_entities("sort them by date ascending").order == "modified_asc"
    e = extract_entities("list files sorted by size smallest first")
    assert (e.order, e.limit) == ("size_asc", None)
    e = extract_entities("list all recently created files")
    assert (e.order, e.recent, e.item_kind) == ("created_desc", "created", "file")
    assert extract_entities("show recent files").order == "modified_desc"
    assert extract_entities("list files in Archive").order is None


def test_details():
    assert extract_entities("list all files with dates").details is True
    assert extract_entities("list files in Archive with sizes").details is True
    assert extract_entities("show details of a.pdf").details is True
    assert extract_entities("list files in Archive").details is False


# --------------------------------------------------------- splitting and NLP
def test_questions_split_into_steps():
    assert split_clauses("List all files in Archive and list the largest") == [
        "List all files in Archive", "list the largest"]
    assert len(split_clauses("List files in Archive and count them")) == 2
    assert len(split_clauses("Find recently modified files and sort them by date")) == 2
    assert len(split_clauses("list files in Archive and how many are there")) == 2
    assert len(split_clauses("show me what is in notes.txt")) == 1


def test_the_reported_compound_sentence_is_understood():
    r = analyze("List all files in Archive and list the largest", Fake())
    assert r.status == NLPStatus.OK and len(r.clauses) == 2


def test_questions_need_something_to_ask_about():
    assert analyze("give me the contents", Fake()).status == NLPStatus.NEEDS_CLARIFICATION
    assert analyze("what is the size", Fake()).status == NLPStatus.NEEDS_CLARIFICATION
    assert analyze("how many files are in Archive", Fake()).status == NLPStatus.OK
    assert analyze("how big is it", Fake()).status == NLPStatus.NEEDS_CLARIFICATION
    assert analyze("how big is it", Fake(), has_subject=True).status == NLPStatus.OK


def test_negated_questions_are_not_answered():
    assert "READ_TEXT_FILE" in negated_intents("never show me its contents")
    assert negated_intents("don't read notes.txt") == {"READ_TEXT_FILE"}
    assert analyze("Don't give me the contents of notes.txt", Fake()).status != NLPStatus.OK


# ------------------------------------------------------------------ planner
SUBJECT = r"D:\Work\Archive\Hello.txt"


def clause(intent, text):
    return ClauseResult(text=text, status=NLPStatus.OK, intent=intent, confidence=1.0,
                        margin=1.0, entities=extract_entities(text))


def plan_for(*clauses, subject=None):
    nlp = NLPResult(original=" ".join(c.text for c in clauses), status=NLPStatus.OK,
                    clauses=list(clauses))
    return build_plan(nlp, today=date(2026, 10, 28), subject=subject)


def test_counting_a_folder_becomes_a_listing_with_an_answer():
    t = plan_for(clause("FILE_INFO", "how many files are in Archive")).tasks[0]
    assert t.action == "list_files" and t.approval_required is False
    assert t.parameters == {"scope": {"name": "Archive"}, "file_types": [], "date_filter": None,
                            "kind": "file", "answer": "count"}


def test_info_about_one_file():
    t = plan_for(clause("FILE_INFO", "what is the size of a.pdf")).tasks[0]
    assert t.action == "file_info"
    assert t.parameters == {"target": {"filename": "a.pdf"}, "fields": ["size"]}
    t = plan_for(clause("FILE_INFO", "show details of a.pdf in Archive")).tasks[0]
    assert t.parameters == {"target": {"relative": "Archive\\a.pdf"}}


def test_reading_a_text_file():
    t = plan_for(clause("READ_TEXT_FILE", "give me the contents of Hello.txt in Archive")).tasks[0]
    assert t.action == "read_text_file" and t.approval_required is False
    assert t.parameters == {"target": {"relative": "Archive\\Hello.txt"}}


def test_a_remembered_file_can_be_read_without_approval():
    t = plan_for(clause("READ_TEXT_FILE", "show me its contents"), subject=SUBJECT).tasks[0]
    assert t.parameters == {"target": {"path": SUBJECT}} and t.approval_required is False
    with pytest.raises(PlanningError):
        plan_for(clause("READ_TEXT_FILE", "show me its contents"))


def test_the_five_largest_files():
    t = plan_for(clause("SEARCH", "find the five largest files in Downloads")).tasks[0]
    assert t.parameters == {"filenames": [], "names": [], "file_types": [], "date_filter": None,
                            "scope": {"name": "Downloads"}, "kind": "file",
                            "sort": "size_desc", "limit": 5}


def test_refining_the_results_of_an_earlier_step():
    p = plan_for(clause("LIST", "list all files in Archive"), clause("LIST", "list the largest"))
    t = p.tasks[1]
    assert t.action == "refine_results" and t.dependencies == ["t1"]
    assert t.parameters == {"from_task": "t1", "sort": "size_desc", "limit": 1}
    assert t.approval_required is False


def test_counting_and_showing_the_top_few():
    p = plan_for(clause("LIST", "list files in Archive"), clause("FILE_INFO", "count them"))
    assert p.tasks[1].parameters == {"from_task": "t1", "answer": "count"}
    p = plan_for(clause("LIST", "list all PDFs in Archive"),
                 clause("LIST", "show the largest three"))
    assert p.tasks[1].parameters == {"from_task": "t1", "sort": "size_desc", "limit": 3}


def test_sorting_the_earlier_results_by_date_shows_the_dates():
    p = plan_for(clause("SEARCH", "find recently modified files"),
                 clause("LIST", "sort them by date"))
    t = p.tasks[1]
    assert t.action == "refine_results"
    assert t.parameters == {"from_task": "t1", "sort": "modified_desc", "details": True}


def test_refining_has_nothing_to_work_on_alone():
    with pytest.raises(PlanningError):
        plan_for(clause("FILE_INFO", "count them"))


def test_you_can_open_the_one_result_of_a_refinement():
    p = plan_for(clause("LIST", "list all files in Archive"), clause("LIST", "list the largest"),
                 clause("OPEN", "open it"))
    assert p.tasks[2].parameters == {"target": {"from_task": "t2", "select": "only"}}
    assert p.tasks[2].approval_required is True


# ---------------------------------------------------------------- validator
LISTING = {"scope": None, "file_types": [], "date_filter": None}


def T(tid, action, params, deps=()):
    risk = BASE_RISK[action]
    return Task(task_id=tid, action=action, parameters=params, dependencies=list(deps),
                risk_level=risk, approval_required=risk in APPROVAL_RISKS)


def vplan(*tasks):
    return ExecutionPlan(plan_id="p", request_id="r", tasks=list(tasks))


def test_a_valid_refinement_plan_validates():
    p = vplan(T("t1", "list_files", LISTING),
              T("t2", "refine_results", {"from_task": "t1", "sort": "size_desc", "limit": 2}, ["t1"]))
    assert validate_plan(p) == ["t1", "t2"]
    validate_plan(vplan(T("t1", "file_info", {"target": {"filename": "a.pdf"}, "fields": ["size"]})))


@pytest.mark.parametrize("bad", [
    T("t2", "refine_results", {"from_task": "t1", "limit": 2}),                  # no dependency
    T("t2", "refine_results", {"from_task": "t1"}, ["t1"]),                      # nothing to do
    T("t2", "refine_results", {"from_task": "t1", "limit": 0}, ["t1"]),
    T("t2", "refine_results", {"from_task": "t1", "limit": 101}, ["t1"]),
    T("t2", "refine_results", {"from_task": "t1", "limit": "3"}, ["t1"]),
    T("t2", "refine_results", {"from_task": "t1", "limit": True}, ["t1"]),
    T("t2", "refine_results", {"from_task": "t1", "sort": "bogus"}, ["t1"]),
    T("t2", "refine_results", {"from_task": "t1", "answer": "avg"}, ["t1"]),
    T("t2", "refine_results", {"from_task": "t1", "details": False}, ["t1"]),
    T("t2", "refine_results", {"from_task": "t1", "kind": "both"}, ["t1"]),
    T("t2", "refine_results", {"from_task": "t1", "limit": 2, "shell": "x"}, ["t1"]),
    T("t2", "file_info", {"target": {"filename": "a.pdf"}, "fields": ["color"]}),
    T("t2", "file_info", {"target": {"filename": "a.pdf"}, "fields": []}),
    T("t2", "list_files", {**LISTING, "shell": "x"}),
])
def test_bad_question_plans_are_rejected(bad):
    with pytest.raises(PlanningError):
        validate_plan(vplan(T("t1", "list_files", LISTING), bad))


def test_refining_the_result_of_a_create_step_is_rejected():
    p = vplan(T("t1", "create_folder", {"name": "X"}),
              T("t2", "refine_results", {"from_task": "t1", "limit": 1}, ["t1"]))
    with pytest.raises(PlanningError):
        validate_plan(p)


# ------------------------------------------------------------------ answers
def fi(root, name, size=0, is_dir=False, modified=0.0, created=0.0):
    return FileInfo(str(Path(root) / name), name, is_dir, size, modified, created)


@pytest.mark.parametrize("n, text", [(0, "0 B"), (10, "10 B"), (1023, "1023 B"), (1024, "1 KB"),
                                     (1536, "1.5 KB"), (10240, "10 KB"), (1048576, "1 MB"),
                                     (5 * 1024 ** 3, "5 GB")])
def test_human_size(n, text):
    assert human_size(n) == text


def test_fmt_time():
    assert fmt_time(datetime(2026, 10, 5, 12, 30).timestamp()) == "2026-10-05 12:30"
    assert fmt_time(0) == "unknown" and fmt_time(None) == "unknown"


def sample(tmp_path):
    return [fi(tmp_path, "a", 10), fi(tmp_path, "b", 100), fi(tmp_path, "c", 50),
            fi(tmp_path, "sub", is_dir=True)]


def test_counting(tmp_path):
    items = sample(tmp_path)
    a = build_answer(items, False, scope="S", recursive=False, kind="file", answer="count")
    assert (a.headline, a.count) == ("3 files in S (not counting subfolders)", 3)
    a = build_answer(items, False, scope="S", recursive=True, kind="folder", answer="count")
    assert a.headline == "1 folder in S (including subfolders)"
    a = build_answer(items, True, scope="S", recursive=False, answer="count")
    assert a.headline.startswith("At least 4 items in S")


def test_total_size(tmp_path):
    items = [fi(tmp_path, "a", 1024), fi(tmp_path, "b", 1024 * 1024), fi(tmp_path, "sub", is_dir=True)]
    a = build_answer(items, False, scope="S", recursive=False, answer="total_size")
    assert "1 MB in 2 files" in a.headline and "Folders themselves" in a.headline
    with pytest.raises(AnswerError):
        build_answer(items, True, scope="S", recursive=False, answer="total_size")


def test_ranking(tmp_path):
    items = sample(tmp_path)
    a = build_answer(items, False, scope="S", recursive=False, sort="size_desc", limit=1)
    assert a.headline == "Largest file in S:" and a.shown[0].name == "b"
    assert "100 B" in a.lines[0] and any("folder(s) skipped" in n for n in a.lines)
    a = build_answer(items, False, scope="S", recursive=False, sort="size_desc", limit=2)
    assert a.headline == "2 files in S, largest first"
    assert [i.name for i in a.shown] == ["b", "c"]
    a = build_answer(items, False, scope="S", recursive=False, sort="name_asc", kind="file")
    assert [i.name for i in a.shown] == ["a", "b", "c"]


def test_ties_are_mentioned_not_hidden(tmp_path):
    items = [fi(tmp_path, "a", 10), fi(tmp_path, "b", 10), fi(tmp_path, "c", 5)]
    a = build_answer(items, False, scope="S", recursive=False, sort="size_desc", limit=1)
    assert any("same value" in line for line in a.lines)


def test_a_cut_off_list_is_never_ranked(tmp_path):
    with pytest.raises(AnswerError):
        build_answer(sample(tmp_path), True, scope="S", recursive=False, sort="size_desc", limit=1)
    a = build_answer(sample(tmp_path), True, scope="S", recursive=False)       # plain listing is fine
    assert any("incomplete" in line for line in a.lines)


def test_empty_and_details(tmp_path):
    a = build_answer([], False, scope="S", recursive=False, kind="file")
    assert a.headline == "No files found in S" and a.count == 0
    when = datetime(2026, 10, 5, 12, 30).timestamp()
    a = build_answer([fi(tmp_path, "a", 10, modified=when)], False, scope="S", recursive=False,
                     details=True)
    assert "10 B" in a.lines[0] and "modified 2026-10-05 12:30" in a.lines[0]
    assert "created unknown" in a.lines[0]


def test_info_about_one_item(tmp_path):
    when = datetime(2026, 10, 5, 12, 30).timestamp()
    item = fi(tmp_path, "a.pdf", 1536, modified=when, created=when)
    full = build_info(item, [], None)
    assert full.headline == "a.pdf" and "Type: PDF file (.pdf)" in full.lines
    assert "Size: 1.5 KB (1,536 bytes)" in full.lines and str(tmp_path) in full.lines[-1]
    assert build_info(item, ["size"], None).headline == "a.pdf: 1.5 KB"
    assert build_info(item, ["size", "type"], None).headline == "a.pdf: 1.5 KB, PDF file (.pdf)"
    folder = fi(tmp_path, "Docs", is_dir=True)

    class Listing:
        truncated = False
        items = [fi(tmp_path, "x", 10), fi(tmp_path, "y", 20), fi(tmp_path, "z", is_dir=True)]

    head = build_info(folder, [], Listing()).headline
    assert "2 file(s) and 1 folder(s)" in head and "30 B" in head


# ------------------------------------------------- reading text and its rules
def test_reading_plain_text(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"hello\nworld\n")
    r = read_text(f)
    assert (r.text, r.lines_shown, r.truncated, r.encoding, r.empty, r.size) == (
        "hello\nworld", 2, False, "UTF-8", False, 12)
    f.write_bytes(b"a\r\nb\r\n")
    assert read_text(f).text == "a\nb"
    f.write_bytes(b"\xef\xbb\xbfhi")
    assert read_text(f).text == "hi"


def test_reading_other_encodings(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"caf\xe9\n")
    r = read_text(f)
    assert r.text == "caf\u00e9" and r.encoding == "Windows-1252"
    f.write_bytes("hi\n".encode("utf-16"))
    r = read_text(f)
    assert r.text == "hi" and r.encoding == "UTF-16"


def test_binary_and_empty_and_invalid(tmp_path):
    f = tmp_path / "a.txt"
    for data in (b"abc\x00def", b"\x01\x02\x03" * 100):
        f.write_bytes(data)
        with pytest.raises(ToolError, match="binary"):
            read_text(f)
    f.write_bytes(b"")
    assert read_text(f).empty is True
    with pytest.raises(ToolError):
        read_text(tmp_path)
    with pytest.raises(ToolError):
        read_text(Path("relative.txt"))


def test_long_files_are_cut_not_loaded_whole(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"x\n" * 300)
    r = read_text(f)
    assert r.truncated is True and r.lines_shown == 200
    f.write_bytes(b"a" * 1000)
    r = read_text(f, max_bytes=100)
    assert r.truncated is True and len(r.text) == 100
    f.write_bytes("\u00e9".encode("utf-8") * 100)                    # cut in the middle of a character
    r = read_text(f, max_bytes=101)
    assert len(r.text) == 50 and r.truncated is True
    f.write_bytes(b"a" * 50)
    assert len(read_text(f, max_chars=10).text) == 10


def test_sensitive_names():
    for name in ("passwords.txt", ".env", ".env.local", "id_rsa", "cert.pem", "my_token_list.txt",
                 "credentials.csv", "vault.kdbx"):
        assert is_sensitive_name(name), name
    for name in ("notes.txt", "report.pdf", "Hello.txt"):
        assert not is_sensitive_name(name), name


def test_read_rules(tmp_path):
    root = tmp_path.resolve()
    cfg = SecurityConfig(allowed_roots=(root,), protected_paths=(), default_scope=root)
    for name in ("a.txt", "a.json", "a.md"):
        (root / name).write_text("x")
        assert read_problems(cfg, root / name) == []
    (root / "a.pdf").write_bytes(b"x")
    (root / "passwords.txt").write_text("x")
    assert "text files" in read_problems(cfg, root / "a.pdf")[0]
    assert "passwords or keys" in read_problems(cfg, root / "passwords.txt")[0]
    assert "isn't a file" in read_problems(cfg, root)[0]


# --------------------------------------------------- whole conversations
class Env:
    pass


def ts(y, m, d):
    return datetime(y, m, d, 12).timestamp()


@pytest.fixture
def env(tmp_path):
    base = tmp_path.resolve()
    e = Env()
    e.base, e.root = base, base / "Sandbox"
    e.archive = e.root / "Archive"
    (e.archive / "sub").mkdir(parents=True)
    (base / "Outside").mkdir()

    def put(path, data, when):
        path.write_bytes(data)
        os.utime(path, (when, when))

    put(e.archive / "a.pdf", b"x" * 10, ts(2026, 9, 1))
    put(e.archive / "b.pdf", b"x" * 100, ts(2026, 10, 10))
    put(e.archive / "Hello.txt", b"hello world\n", ts(2026, 10, 20))
    put(e.archive / "passwords.txt", b"hunter2\n", ts(2026, 10, 21))
    put(e.archive / "image.png", b"\x89PNG\r\n\x1a\n", ts(2026, 10, 22))
    put(e.archive / "sub" / "deep.txt", b"abc", ts(2026, 10, 1))
    put(e.root / "binary.txt", bytes(range(32)) * 4, ts(2026, 8, 1))
    e.policy = PathPolicy(SecurityConfig(allowed_roots=(e.root,), protected_paths=(),
                                         default_scope=e.root))
    db = Database(base / "app.db")
    e.history = HistoryStore(db, SettingsStore(db))
    e.assistant = Assistant(Fake(), e.policy, journal_dir=base / "journal",
                            backup_dir=base / "bak", history=e.history,
                            today=lambda: date(2026, 10, 28))
    return e


def answer(env, text):
    turn = env.assistant.handle(text)
    assert turn.kind == "executed", turn.message
    return turn.message


def test_counting_and_totals(env):
    assert "5 files in" in answer(env, "how many files are in Archive")
    assert "1 folder in" in answer(env, "how many folders are in Archive")
    assert "138 B in 5 files" in answer(env, "what is the total size of all files in Archive")


def test_info_about_a_file(env):
    assert "b.pdf: 100 B" in answer(env, "what is the size of b.pdf in Archive")
    assert "Type: PDF file (.pdf)" in answer(env, "show details of a.pdf in Archive")


def test_the_compound_request_from_the_bug_report(env):
    msg = answer(env, "List all files in Archive and list the largest")
    assert "Largest file" in msg and "b.pdf" in msg and "100 B" in msg


def test_list_then_count_them(env):
    assert "5 items in" in answer(env, "list files in Archive and count them")


def test_list_pdfs_and_show_the_largest_three(env):
    msg = answer(env, "List all PDFs in Archive and show the largest three")
    assert "2 files in" in msg and "largest first" in msg
    ranked = msg.split("largest first", 1)[1]            # only the ranked answer, not the first listing
    assert ranked.index("b.pdf") < ranked.index("a.pdf")

def test_the_five_largest_files_search_is_recursive_and_ranked(env):
    msg = answer(env, "Find the five largest files in Archive")
    assert "5 files in" in msg and "largest first" in msg
    assert "b.pdf" in msg and "deep.txt" not in msg


def test_sorting_and_dates(env):
    msg = answer(env, "list files in Archive sorted by size")
    assert "largest first" in msg and msg.index("b.pdf") < msg.index("a.pdf")
    msg = answer(env, "list files in Archive sorted by date")
    assert "most recently modified first" in msg
    assert msg.index("image.png") < msg.index("a.pdf")
    msg = answer(env, "list all files in Archive with dates")
    assert "modified 2026-10-10 12:00" in msg and "created " in msg


def test_recent_files_are_files_only_and_newest_first(env):
    msg = answer(env, "find recently modified files in Archive")
    assert msg.index("image.png") < msg.index("deep.txt") < msg.index("a.pdf")
    msg = answer(env, "list all recently created files in Archive")
    assert "newest created first" in msg and "sub" not in msg.split("first", 1)[1]


def test_a_cut_off_search_is_not_ranked(env, monkeypatch):
    monkeypatch.setattr("backend.tools.filesystem.scan.MAX_RESULTS", 2)
    turn = env.assistant.handle("find the largest file in Archive")
    assert turn.kind == "blocked" and "rank" in turn.message


def test_reading_a_text_file_and_then_using_it(env):
    msg = answer(env, "give me the contents of Hello.txt in Archive")
    assert "hello world" in msg and "Contents of" in msg
    assert env.assistant.context.subject() == str(env.archive / "Hello.txt")
    turn = env.assistant.handle("write bye in it")
    assert turn.kind == "needs_approval" and str(env.archive / "Hello.txt") in turn.message
    assert env.assistant.approve(turn.turn_id, turn.digest).kind == "executed"
    assert (env.archive / "Hello.txt").read_bytes() == b"hello world\nbye\n"


def test_file_contents_never_reach_history_or_the_journal(env):
    answer(env, "give me the contents of Hello.txt in Archive")
    item = env.history.recent(5)[0][0]
    stored = env.history.get(item["id"])["summary"]
    assert "hello world" not in stored and "Contents of" in stored
    for journal in (env.base / "journal").glob("*.jsonl"):
        assert "hello world" not in journal.read_text(encoding="utf-8")


@pytest.mark.parametrize("text, expected", [
    ("give me the contents of image.png in Archive", "text files"),
    ("give me the contents of a.pdf in Archive", "text files"),
    ("give me the contents of passwords.txt in Archive", "passwords or keys"),
    ("give me the contents of binary.txt", "binary"),
    ("give me the contents of nothing.txt in Archive", "doesn't exist"),
    ("give me the contents of x.txt in Outside", "can't find"),
])
def test_files_that_must_not_be_shown_are_refused(env, text, expected):
    turn = env.assistant.handle(text)
    assert turn.kind == "blocked" and expected in turn.message
    assert "hunter2" not in turn.message

def test_a_verb_inside_a_file_name_does_not_split_the_sentence():
    assert len(split_clauses("open Notes and Open.txt")) == 1
    assert len(split_clauses("list files in Archive and open the largest")) == 2