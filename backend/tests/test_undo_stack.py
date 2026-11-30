import os
import shutil
import time
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.execution.engine import Tools
from backend.execution.file_journal import FileJournal, acknowledge
from backend.execution.prepare import Operation
from backend.execution.undostack import MAX_ENTRIES, undo_stack
from backend.nlp.confidence import Confidence
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.tools.filesystem import files

TOKEN = "t" * 32
H = {"X-Session-Token": TOKEN}


class Fake:
    MAP = {"move": "MOVE", "create": "CREATE_FOLDER", "list": "LIST", "delete": "DELETE",
           "write": "EDIT_TEXT_FILE"}

    def predict(self, text):
        return Confidence(self.MAP.get(text.split()[0].lower(), "UNSUPPORTED"), 0.95,
                          "UNSUPPORTED", 0.9)


class Env:
    pass


@pytest.fixture
def env(tmp_path):
    base = tmp_path.resolve()
    e = Env()
    e.base, e.root = base, base / "Sandbox"
    e.inbox, e.archive = e.root / "Inbox", e.root / "Archive"
    for d in (e.inbox, e.archive, base / "bin"):
        d.mkdir(parents=True)
    for name in ("a.pdf", "b.pdf"):
        (e.inbox / name).write_bytes(name.encode())
    (e.root / "notes.txt").write_text("hello\n")
    bin_dir = base / "bin"
    e.tools = Tools(move_to_recycle_bin=lambda p: files.move_to_recycle_bin(
        p, trash=lambda x: shutil.move(x, str(bin_dir / Path(x).name))))

    def make():
        policy = PathPolicy(SecurityConfig(allowed_roots=(e.root,), protected_paths=(),
                                           default_scope=e.root))
        return Assistant(Fake(), policy, journal_dir=base / "journal", backup_dir=base / "bak",
                         tools=e.tools, today=lambda: date(2026, 10, 28))

    e.make = make
    e.assistant = make()
    e.stack = lambda **kw: undo_stack(base / "journal", base / "bak", **kw)
    return e


def do(assistant, text):
    turn = assistant.handle(text)
    if turn.kind == "needs_approval":
        turn = assistant.approve(turn.turn_id, turn.digest)
    assert turn.kind == "executed" and turn.report.succeeded, turn.message
    return turn


# -------------------------------------------------------------------- the list
def test_newest_first_and_read_only_runs_are_skipped(env):
    do(env.assistant, "create a folder named One")
    do(env.assistant, "list files")                          # a read-only run changes nothing
    do(env.assistant, "create a folder named Two")
    entries = env.stack()
    assert [e.title for e in entries] == [f"Create folder {env.root / 'Two'}",
                                          f"Create folder {env.root / 'One'}"]
    assert all(not e.partial for e in entries)


def test_a_big_change_gets_a_short_title(env):
    do(env.assistant, "move all PDFs in Inbox to Archive")
    entry = env.stack()[0]
    assert entry.title.startswith("Move ") and "(and 1 more)" in entry.title and len(entry.steps) == 2


def test_the_list_is_limited_in_size_and_age(env):
    for i in range(MAX_ENTRIES + 2):
        do(env.assistant, f"create a folder named F{i}")
    entries = env.stack()
    assert len(entries) == MAX_ENTRIES and "F11" in entries[0].title
    assert env.stack(now=time.time() + 31 * 86400) == []


def test_unfinished_and_reviewed_runs_are_not_on_the_list(env):
    op = Operation("t1", "create_folder", None, str(env.root / "X"), {}, "medium")
    j = FileJournal(env.base / "journal")
    j.start("p", "d", [op])
    j.before(0, op)                                           # the program "crashed" here
    assert env.stack() == []
    acknowledge(j.path)
    assert env.stack() == []


# -------------------------------------------------------------------- undoing
def test_undo_survives_a_restart(env):
    do(env.assistant, "move all PDFs in Inbox to Archive")
    fresh = env.make()                                        # the app was closed and reopened
    assert len(fresh.undo_preview()) == 2
    outcomes = fresh.undo_last(confirmed=True)
    assert [o.status for o in outcomes] == ["undone", "undone"]
    assert (env.inbox / "a.pdf").exists() and not any(env.archive.iterdir())
    assert fresh.undo_preview() == [] and env.make().undo_preview() == []


def test_the_newest_change_is_undone_first_then_the_one_before(env):
    a = env.assistant
    do(a, "create a folder named One")
    do(a, "create a folder named Two")
    assert [e["steps"] for e in a.undo_entries()] == [1, 1]
    a.undo_last(confirmed=True)
    assert not (env.root / "Two").exists() and (env.root / "One").exists()
    a.undo_last(confirmed=True)
    assert not (env.root / "One").exists()
    assert a.undo_last(confirmed=True) == []


def test_a_read_only_request_does_not_hide_the_last_change(env):
    do(env.assistant, "create a folder named One")
    do(env.assistant, "list files")
    assert len(env.assistant.undo_preview()) == 1


def test_undo_needs_confirmation(env):
    do(env.assistant, "create a folder named One")
    with pytest.raises(PermissionError):
        env.assistant.undo_last()
    assert (env.root / "One").exists()


def test_a_failed_step_is_kept_across_restarts(env):
    a = env.assistant
    do(a, "move all PDFs in Inbox to Archive")
    (env.inbox / "a.pdf").write_bytes(b"someone else's file")      # blocks undoing a.pdf
    assert sorted(o.status for o in a.undo_last(confirmed=True)) == ["failed", "undone"]
    fresh = env.make()
    assert len(fresh.undo_preview()) == 1 and fresh.undo_entries()[0]["partial"] is True
    (env.inbox / "a.pdf").unlink()
    assert [o.status for o in fresh.undo_last(confirmed=True)] == ["undone"]
    assert env.make().undo_preview() == []


def test_a_stuck_change_can_be_forgotten_without_touching_files(env):
    a = env.assistant
    do(a, "move all PDFs in Inbox to Archive")
    (env.inbox / "a.pdf").write_bytes(b"x")
    a.undo_last(confirmed=True)                                    # one step fails and stays
    stuck = a.undo_entries()[0]["run_id"]
    before = sorted(p.name for p in env.archive.iterdir())
    a.dismiss_undo(stuck)
    assert a.undo_preview() == [] and env.make().undo_preview() == []
    assert sorted(p.name for p in env.archive.iterdir()) == before
    for bad in (stuck, "nope.jsonl", r"..\..\x.jsonl", str(env.base / "x.jsonl")):
        with pytest.raises(LookupError):
            a.dismiss_undo(bad)


def test_a_delete_is_acknowledged_once(env):
    a = env.assistant
    do(a, "delete a.pdf in Inbox")
    assert len(a.undo_preview()) == 1
    outcomes = a.undo_last(confirmed=True)
    assert [o.status for o in outcomes] == ["manual"] and "Recycle Bin" in outcomes[0].message
    assert a.undo_preview() == [] and env.make().undo_preview() == []


# -------------------------------------------------------------------- cleanup
def test_cleanup_keeps_what_the_undo_list_still_needs(env):
    a = env.assistant
    do(a, "write hi in notes.txt")
    old = time.time() - 100 * 86400
    for p in [*(env.base / "journal").glob("*.jsonl"), *(env.base / "bak").glob("*.bak")]:
        os.utime(p, (old, old))
    cleanup = a.storage_info(30)["cleanup"]
    assert cleanup["journals"] == 0 and cleanup["backups"] == 0 and cleanup["kept_needed"] == 2
    a.undo_last(confirmed=True)                                    # nothing left to undo
    assert (env.root / "notes.txt").read_text() == "hello\n"
    assert a.storage_info(30)["cleanup"]["backups"] == 1           # the backup is now free to go


# ------------------------------------------------------------------------ API
def test_the_api_lists_and_forgets_changes(env):
    client = TestClient(create_app(env.assistant, TOKEN), base_url="http://127.0.0.1")
    do(env.assistant, "create a folder named One")
    data = client.get("/api/undo", headers=H).json()
    assert len(data["steps"]) == 1 and data["entries"][0]["title"].startswith("Create folder")
    assert set(data["entries"][0]) == {"run_id", "started_at", "title", "steps", "partial"}
    run_id = data["entries"][0]["run_id"]
    assert client.post("/api/undo/dismiss", json={"run_id": run_id}).status_code == 401
    assert client.post("/api/undo/dismiss", json={"run_id": "nope.jsonl"}, headers=H).status_code == 404
    assert client.post("/api/undo/dismiss", json={"run_id": run_id}, headers=H).json() == {"ok": True}
    assert client.get("/api/undo", headers=H).json() == {"steps": [], "entries": []}