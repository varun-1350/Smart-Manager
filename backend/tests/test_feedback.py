import json
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.nlp.intents import FEEDBACK_CHOICES, LABELS
from backend.nlp.training import merge_feedback
from backend.storage.db import SCHEMA_VERSION, Database, _V1, _V2
from backend.storage.feedback import FeedbackStore

TOKEN = "t" * 32
H = {"X-Session-Token": TOKEN}


@pytest.fixture
def store(tmp_path):
    return FeedbackStore(Database(tmp_path / "app.db"))


# ------------------------------------------------------------------- storage
def test_a_version_2_database_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(_V1)
    conn.executescript(_V2)
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()
    db = Database(path)
    with db.connection() as c:
        assert c.execute("SELECT COUNT(*) FROM feedback").fetchone()[0] == 0
        assert c.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 3


def test_saving_and_listing(store):
    a = store.add("  put a.pdf in archive  ", "MOVE")
    assert store.pending() == [{"id": a, "created_at": store.pending()[0]["created_at"],
                                "text": "put a.pdf in archive", "intent": "MOVE"}]
    assert store.count_pending() == 1


def test_the_same_correction_twice_is_one(store):
    first = store.add("Put a.pdf in Archive", "MOVE")
    assert store.add("put a.pdf in archive", "MOVE") == first
    assert store.count_pending() == 1
    store.add("put a.pdf in archive", "COPY_PATH_TO_CLIPBOARD")       # a different meaning is separate
    assert store.count_pending() == 2


@pytest.mark.parametrize("text, intent", [("", "MOVE"), ("   ", "MOVE"), ("x" * 1001, "MOVE"),
                                          ("ok", "NOT_AN_INTENT"), ("ok", ""), (None, "MOVE"),
                                          (5, "MOVE"), ("ok", None)])
def test_bad_corrections_are_refused(store, text, intent):
    with pytest.raises(ValueError):
        store.add(text, intent)
    assert store.count_pending() == 0


def test_control_characters_are_removed_and_sql_is_inert(store):
    store.add("a\x00b'); DROP TABLE feedback;--", "UNSUPPORTED")
    assert store.pending()[0]["text"] == "ab'); DROP TABLE feedback;--"


def test_the_list_is_capped_keeping_the_newest(store, monkeypatch):
    monkeypatch.setattr(FeedbackStore, "MAX_ROWS", 3)
    for i in range(5):
        store.add(f"sentence {i}", "MOVE")
    assert [r["text"] for r in store.pending()] == ["sentence 2", "sentence 3", "sentence 4"]


def test_merged_rows_stop_being_pending_and_clear_removes_everything(store):
    a = store.add("one", "MOVE")
    store.add("two", "DELETE")
    store.mark_merged([a])
    assert [r["text"] for r in store.pending()] == ["two"]
    assert store.clear() == 2 and store.count_pending() == 0


def test_every_offered_choice_is_a_real_label():
    keys = [k for k, _ in FEEDBACK_CHOICES]
    assert set(keys) <= set(LABELS) and len(keys) == len(set(keys))
    assert "UNSUPPORTED" in keys and "COPY_TO_CLIPBOARD" not in keys


# --------------------------------------------------------------------- merge
def test_merge_rows_adds_skips_duplicates_and_reports_conflicts():
    manual = {"MOVE": ["old one"]}
    known = {"move filetoken to archive": "MOVE", "open filetoken": "OPEN"}
    rows = [(1, "move a.pdf to Archive", "MOVE"),            # already known
            (2, "yeet a.pdf to Archive", "MOVE"),            # new
            (3, "open b.pdf", "DELETE"),                     # contradicts existing training
            (4, "something", "BOGUS"),
            (5, "yeet b.pdf to Archive", "MOVE")]            # masks to the same text as row 2
    added, dupes, conflicts, invalid, done = merge_feedback.merge_rows(rows, manual, known)
    assert added == {"MOVE": 1} and dupes == 2 and done == [1, 2, 5]
    assert len(conflicts) == 1 and "OPEN" in conflicts[0] and len(invalid) == 1
    assert manual == {"MOVE": ["old one", "yeet a.pdf to Archive"]}


def test_the_two_clipboard_labels_count_as_the_same_answer():
    known = {"copy filetoken": "COPY_TO_CLIPBOARD"}
    _, dupes, conflicts, _, _ = merge_feedback.merge_rows(
        [(1, "copy a.pdf", "COPY_PATH_TO_CLIPBOARD")], {}, known)
    assert dupes == 1 and conflicts == []


@pytest.fixture
def merge_env(tmp_path, monkeypatch):
    monkeypatch.setattr(merge_feedback, "load_training_data", lambda: ([], []))
    db = Database(tmp_path / "app.db")
    s = FeedbackStore(db)
    s.add("yeet a.pdf to Archive", "MOVE")
    s.add("zonk the report", "DELETE")
    return s, tmp_path / "app.db", tmp_path / "manual.json"


def run_merge(db, manual, *extra):
    return merge_feedback.main(["--db", str(db), "--manual", str(manual), *extra])


def test_a_dry_run_changes_nothing(merge_env):
    s, db, manual = merge_env
    assert run_merge(db, manual, "--dry-run") == 0
    assert not manual.exists() and s.count_pending() == 2


def test_merging_writes_the_file_keeps_a_backup_and_marks_rows(merge_env):
    s, db, manual = merge_env
    manual.write_text(json.dumps({"OPEN": ["pull up a.txt"]}), encoding="utf-8")
    assert run_merge(db, manual) == 0
    data = json.loads(manual.read_text(encoding="utf-8"))
    assert data == {"OPEN": ["pull up a.txt"], "MOVE": ["yeet a.pdf to Archive"],
                    "DELETE": ["zonk the report"]}
    assert json.loads(manual.with_name("manual.json.bak").read_text()) == {"OPEN": ["pull up a.txt"]}
    assert s.count_pending() == 0
    assert run_merge(db, manual) == 0                                  # nothing left to do


def test_merge_problems_are_reported_not_hidden(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(merge_feedback, "load_training_data", lambda: ([], []))
    assert run_merge(tmp_path / "missing.db", tmp_path / "m.json") == 1
    db = Database(tmp_path / "app.db")
    bad = tmp_path / "m.json"
    bad.write_text("[1, 2]")
    FeedbackStore(db).add("x y z", "MOVE")
    assert run_merge(tmp_path / "app.db", bad) == 1
    assert "JSON object" in capsys.readouterr().out


# ----------------------------------------------------------------------- API
@pytest.fixture
def client(tmp_path):
    s = FeedbackStore(Database(tmp_path / "app.db"))
    app = create_app(SimpleNamespace(), TOKEN, feedback=s)
    c = TestClient(app, base_url="http://127.0.0.1")
    c.store = s
    return c


def test_the_endpoints_need_the_token(client):
    assert client.get("/api/feedback").status_code == 401
    assert client.post("/api/feedback", json={"text": "a", "intent": "MOVE"}).status_code == 401
    assert client.post("/api/feedback/clear", json={"confirm": True}).status_code == 401


def test_saving_over_http(client):
    info = client.get("/api/feedback", headers=H).json()
    assert info["pending"] == 0 and {"key": "MOVE", "label": "Move files"} in info["intents"]
    ok = client.post("/api/feedback", json={"text": "put a.pdf in archive", "intent": "MOVE"}, headers=H)
    assert ok.json() == {"saved": True, "pending": 1}
    bad = client.post("/api/feedback", json={"text": "x", "intent": "NOT_AN_INTENT"}, headers=H)
    assert bad.status_code == 400
    assert client.store.count_pending() == 1


@pytest.mark.parametrize("body", [{"text": "", "intent": "MOVE"}, {"text": "x" * 1001, "intent": "MOVE"},
                                  {"text": "x"}, {"intent": "MOVE"},
                                  {"text": "x", "intent": "MOVE", "extra": 1}])
def test_bad_bodies_are_rejected(client, body):
    assert client.post("/api/feedback", json=body, headers=H).status_code == 422


def test_clearing_needs_confirmation(client):
    client.store.add("a b c", "MOVE")
    assert client.post("/api/feedback/clear", json={"confirm": False}, headers=H).status_code == 400
    assert client.store.count_pending() == 1
    assert client.post("/api/feedback/clear", json={"confirm": True}, headers=H).json() == {"deleted": 1}


def test_unavailable_when_not_configured():
    c = TestClient(create_app(SimpleNamespace(), TOKEN), base_url="http://127.0.0.1")
    assert c.get("/api/feedback", headers=H).status_code == 503