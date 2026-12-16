"""Regression tests for the December audit. Use only temporary data."""
import ctypes
import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.api.app import create_app
from backend.api.schemas import CleanupIn, ClearIn, RunUndoIn, UndoIn
from backend.execution.file_journal import FileJournal, append_event, list_runs
from backend.execution.prepare import Operation
from backend.execution.report import OperationOutcome
from backend.execution.undo import run_undo
from backend.execution.undostack import undo_stack
from backend.nlp.intent_classifier import IntentClassifier
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.tools.filesystem import files, textedit
from backend.tools.filesystem.common import ToolError
from backend.tools.filesystem.scan import scan


@pytest.fixture(scope="module")
def classifier():
    return IntentClassifier.load()


@pytest.fixture
def app(tmp_path, classifier):
    root = tmp_path / "work"
    root.mkdir()
    policy = PathPolicy(SecurityConfig(allowed_roots=(root,), protected_paths=(), default_scope=root))
    return Assistant(classifier, policy, journal_dir=tmp_path/"journal", backup_dir=tmp_path/"backups")


@pytest.mark.parametrize("schema,extra", [(UndoIn, {}), (RunUndoIn, {"run_id":"test"}),
                                          (ClearIn, {}), (CleanupIn, {"days":90})])
def test_confirmation_is_a_json_boolean(schema, extra):
    with pytest.raises(ValidationError):
        schema(confirm="yes", **extra)


def test_permission_error_is_not_an_empty_folder(tmp_path):
    with patch("os.scandir", side_effect=PermissionError("denied")):
        try:
            result = scan(tmp_path, recursive=True)
        except (PermissionError, ToolError):
            return
    assert result.truncated or getattr(result, "errors", None)


def test_undo_preview_stays_bound_to_original_change(app):
    root = app.policy.config.default_scope
    token = "t"*32
    with TestClient(create_app(app,token), base_url="http://127.0.0.1",
                    headers={"X-Session-Token":token}) as c:
        def create(name):
            res = c.post("/api/message", json={"text":f"create a folder named {name}"})
            assert res.json()["kind"] == "executed"
            assert (root/name).is_dir()
        create("First")
        preview = c.get("/api/undo").json()
        assert "First" in preview["steps"][0]
        time.sleep(.01)
        create("Second")
        res = c.post("/api/undo", json={"confirm":True,
                                       "run_id":preview["entries"][0]["run_id"],
                                       "revision":preview["revision"]})
        assert (root/"Second").is_dir(), "Removed an item absent from the preview"
        assert res.status_code in (409,422)


def test_interrupted_undo_is_not_replayed(app):
    target = app.policy.config.default_scope / "sample.txt"
    target.touch()
    j = FileJournal(app.journal_dir)
    op = Operation("t1","create_text_file",None,str(target),{},"low")
    j.start("one","d",[op])
    j.before(0,op)
    j.after(0,op,OperationOutcome(0,"t1",op.action,"create","done","ok",
                                  undo={"op":"remove_empty_file","path":str(target)}))
    assert app.undo_interrupted(j.path.name, confirmed=True)[0].status == "undone"
    assert not target.exists()
    target.touch()
    reports, _ = app.interrupted()
    assert not any(r.undo_steps for r in reports), "Completed recovery step is offered again"


def test_only_original_empty_file_can_be_undone(app):
    path = app.policy.config.default_scope / "test.txt"
    step = files.create_text_file(path).undo
    path.rename(path.with_suffix(".saved"))
    path.touch()
    result = run_undo([step],app.policy)
    assert path.exists() and result[0].status == "failed"


def test_cancel_during_preparation_prevents_creation(app,monkeypatch):
    import backend.services.assistant as service
    real = service.prepare
    def stop_after_prepare(*args, **kw):
        result = real(*args, **kw)
        app.request_cancel()
        return result
    monkeypatch.setattr(service,"prepare",stop_after_prepare)
    app.handle("create a folder named Cancelled")
    assert not (app.policy.config.default_scope/"Cancelled").exists()


def test_edit_journal_omits_literal_payload(tmp_path):
    source = tmp_path/"notes.txt"
    source.write_text("original")
    op = Operation("t1","edit_text_file",str(source),None,
                   {"operation":"append","text":"PRIVATE_MARKER"},"high")
    j = FileJournal(tmp_path/"journal")
    j.start("plan","digest",[op])
    j.before(0,op)
    assert "PRIVATE_MARKER" not in j.path.read_text()


def test_recent_undo_survives_read_only_activity(app):
    app.handle("create a folder named KeepMe")
    directory = Path(app.journal_dir)
    assert undo_stack(directory,app.backup_dir)
    for i in range(201):
        (directory/f"20990101T000000-{i}.jsonl").write_text(
            '{"event":"start","operations":[]}\n{"event":"finish","status":"completed"}\n')
    assert undo_stack(directory,app.backup_dir)


def test_bad_nested_journal_is_reported(app):
    j=FileJournal(app.journal_dir)
    j.start("test","digest",[])
    append_event(j.path,{"event":"before","index":0,"op":{"action":"move_file",
                                                           "source":123,"destination":"d"}})
    reports, errors = app.interrupted()
    assert errors or (reports and reports[0].unknown[0].state == "unclear")


def test_read_only_request_should_scan_once(app):
    import backend.execution.reads as reads
    with patch.object(reads,"scan",wraps=reads.scan) as observed:
        assert app.handle("list files").kind == "executed"
        assert observed.call_count == 1


@pytest.mark.skipif(os.name != "nt", reason="Win32 sharing modes")
def test_windows_locked_edit_preserves_file(tmp_path):
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32",use_last_error=True)
    k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE]
    k.CreateFileW.restype=w.HANDLE
    k.CloseHandle.argtypes=[w.HANDLE]
    path=tmp_path/"locked.txt"
    path.write_bytes(b"original")
    h=k.CreateFileW(str(path),0x80000000,0,None,3,0,None)
    assert h != ctypes.c_void_p(-1).value
    try:
        with pytest.raises((OSError,ToolError)):
            textedit.edit_text(path,"append",text="new",backup_dir=tmp_path/"bak")
    finally:
        k.CloseHandle(h)
    assert path.read_bytes()==b"original"


def test_destructive_request_does_not_run_without_consent(app):
    path=app.policy.config.default_scope/"notes.txt"
    path.write_bytes(b"original")
    turn=app.handle("delete notes.txt")
    assert turn.kind=="needs_approval"
    app.reject(turn.turn_id)
    assert app.approve(turn.turn_id,turn.digest).kind=="error"
    assert path.read_bytes()==b"original"


def test_history_setting_read_failure_does_not_enable_recording(tmp_path):
    import sqlite3
    from backend.storage.db import Database
    from backend.storage.settings import SettingsStore
    store=SettingsStore(Database(tmp_path/"prefs.db"))
    store.set("history_enabled",False)
    with patch.object(store.db,"connection",side_effect=sqlite3.OperationalError("busy")):
        assert not store.get("history_enabled")


def test_after_write_failure_stays_visible_for_recovery(app):
    with patch.object(FileJournal,"after",side_effect=OSError("write failed")):
        turn=app.handle("create a folder named NeedsReview")
    assert (app.policy.config.default_scope/"NeedsReview").is_dir()
    assert turn.report.warnings
    reports, errors = app.interrupted()
    assert reports or errors, "Unrecorded change vanished from recovery after restart"


def test_unreadable_journal_preserves_possible_backup(tmp_path):
    from backend.maintenance import plan_cleanup
    journals=tmp_path/"journal"
    backups=tmp_path/"backup"
    journals.mkdir()
    backups.mkdir()
    (journals/"broken.jsonl").write_text("unreadable")
    backup=backups/"0000000000000000-notes.txt.bak"
    backup.write_text("original")
    os.utime(backup,(1,1))
    plan=plan_cleanup(journals,backups,90)
    assert plan.unreadable == 1
    assert not any(i.path==str(backup) for i in plan.items)


def test_history_off_does_not_store_new_edit_text_in_journal(app,tmp_path):
    from backend.storage.db import Database
    from backend.storage.settings import SettingsStore
    from backend.storage.history import HistoryStore
    db=Database(tmp_path/"prefs.db")
    settings=SettingsStore(db)
    settings.set("history_enabled",False)
    app.history=HistoryStore(db,settings)
    root=app.policy.config.default_scope
    (root/"notes.txt").write_text("original")
    turn=app.handle("write SampleMarker in notes.txt")
    assert turn.kind=="needs_approval"
    result=app.approve(turn.turn_id,turn.digest)
    assert result.report.succeeded
    with db.connection() as conn:
        assert conn.execute("SELECT count(*) FROM history").fetchone()[0] == 0
    runs,errors=list_runs(app.journal_dir)
    assert runs and not errors
    assert all("samplemarker" not in r.path.read_text().lower() for r in runs)


def test_missing_source_stays_missing(app):
    target=app.policy.config.default_scope/"missing.txt"
    response=app.handle("rename missing.txt to final.txt")
    assert response.kind in {"blocked","clarify","error"}
    assert not target.exists() and not target.with_name("final.txt").exists()


def test_malformed_inputs_are_nonmutating(app):
    root=app.policy.config.default_scope
    for text in ["",None,"a"*4001,"bad\x00request"]:
        assert app.handle(text).kind in {"clarify","error"}
    assert not list(root.iterdir())


@pytest.mark.parametrize("request_text,expected", [
    ("list files","list_files"),
    ("find PDFs","search_files"),
    ("read notes.txt","read_text_file"),
    ("how big is notes.txt","file_info"),
    ("create a folder named Reports","create_folder"),
    ("create a text file named fresh.txt","create_text_file"),
    ("open notes.txt","open_file"),
    ("copy the path of notes.txt","copy_path_to_clipboard"),
    ("move notes.txt to Archive","move_file"),
    ("rename notes.txt to report.txt","rename_file"),
    ("write hello in notes.txt","edit_text_file"),
    ("delete notes.txt","move_to_recycle_bin"),
])
def test_shipped_model_through_http(app,request_text,expected):
    from backend.execution.engine import Tools
    from backend.tools.filesystem.common import ToolResult
    root=app.policy.config.default_scope
    (root/"Archive").mkdir()
    note=root/"notes.txt"
    note.write_bytes(b"original")
    (root/"sample.pdf").touch()
    calls=[]
    def simulate(action,path):
        calls.append((action,Path(path)))
        return ToolResult(action,"simulated")
    app.tools=Tools(open_path=lambda p:simulate("open_file",p),
                    copy_path_to_clipboard=lambda p:simulate("copy_path_to_clipboard",p),
                    move_to_recycle_bin=lambda p:simulate("move_to_recycle_bin",p))
    token="t"*32
    with TestClient(create_app(app,token),base_url="http://127.0.0.1",
                    headers={"X-Session-Token":token}) as c:
        turn=c.post("/api/message",json={"text":request_text}).json()
        if expected in {"move_file","rename_file","edit_text_file","move_to_recycle_bin"}:
            assert turn["kind"]=="needs_approval",turn["message"]
            assert not calls and note.read_bytes()==b"original"
            assert turn["preview"]["operations"][0]["action"]==expected
            turn=c.post("/api/approve",json={"turn_id":turn["turn_id"],"digest":turn["digest"]}).json()
        assert turn["kind"]=="executed" and turn["report"]["succeeded"],turn["message"]
        if expected in {"open_file","copy_path_to_clipboard","move_to_recycle_bin"}:
            assert calls==[(expected,note)]
        elif expected=="move_file":
            assert not note.exists() and (root/"Archive"/note.name).read_bytes()==b"original"
        elif expected=="rename_file":
            assert not note.exists() and (root/"report.txt").read_bytes()==b"original"
        elif expected=="edit_text_file":
            assert "hello" in note.read_text()
        elif expected=="create_folder":
            assert (root/"Reports").is_dir()
        elif expected=="create_text_file":
            assert (root/"fresh.txt").is_file()
        else:
            output=turn["report"]["results"][0]["output"]
            if expected=="read_text_file":
                assert "original" in str(output["private"])
            elif expected=="file_info":
                assert "notes.txt" in str(output)
            else:
                assert output["count"]==(2 if expected=="list_files" else 1)



def test_rename_approval_tracks_the_previewed_file(app):
    root=app.policy.config.default_scope
    original=root/"notes.txt"
    original.write_text("before")
    preview=app.handle("rename notes.txt to report.txt")
    assert preview.kind=="needs_approval"
    original.rename(root/"saved.txt")
    original.write_text("unrelated replacement")
    result=app.approve(preview.turn_id,preview.digest)
    assert original.exists() and not (root/"report.txt").exists()
    assert result.kind in {"blocked","error"}


def test_cancel_is_bound_to_active_request(app, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    import backend.services.assistant as service
    started, resume = threading.Event(), threading.Event()
    prepare = service.prepare

    def pause(*args, **kw):
        started.set()
        assert resume.wait(8)
        return prepare(*args, **kw)

    monkeypatch.setattr(service, "prepare", pause)
    token = "t" * 32
    with TestClient(create_app(app, token), base_url="http://127.0.0.1",
                    headers={"X-Session-Token": token}) as client, ThreadPoolExecutor(1) as pool:
        headers = {"X-Request-ID": "current"}
        job = pool.submit(client.post, "/api/message", headers=headers,
                          json={"text": "create a folder named Stopped"})
        try:
            assert started.wait(5)
            assert client.get("/api/progress").status_code == 200
            assert client.post("/api/message", json={"text": "list files"}).status_code == 409
            assert client.post("/api/cancel", headers={"X-Request-ID": "old"}).status_code == 409
            assert client.post("/api/cancel", headers=headers).status_code == 200
        finally:
            resume.set()
        assert job.result(timeout=5).status_code == 200
        assert not (app.policy.config.default_scope / "Stopped").exists()


def test_shipped_model_rejects_speech(classifier):
    from backend.nlp.pipeline import analyze
    from backend.nlp.result import NLPStatus
    assert analyze("read thesis.docx aloud", classifier).status == NLPStatus.UNSUPPORTED


def test_staged_write_keeps_last_version(tmp_path):
    from backend.atomic import staged_file
    target = tmp_path / "data.json"
    target.write_text("original")
    with pytest.raises(OSError):
        with staged_file(target) as staging:
            staging.write_text("partial")
            raise OSError("disk unavailable")
    assert target.read_text() == "original" and list(tmp_path.iterdir()) == [target]


def test_cleanup_rejects_stale_preview(app):
    token = "t" * 32
    with TestClient(create_app(app, token), base_url="http://127.0.0.1",
                    headers={"X-Session-Token": token}) as c:
        preview = c.get("/api/maintenance").json()
        backup = Path(app.backup_dir) / "old.bak"
        backup.parent.mkdir(exist_ok=True)
        backup.touch()
        os.utime(backup, (1, 1))
        result = c.post("/api/maintenance/run", json={
            "days": 90, "confirm": True, "revision": preview["revision"]})
        assert result.status_code == 409 and backup.exists()


def test_edit_restore_keeps_an_earlier_create_undoable(app):
    root = app.policy.config.default_scope
    assert app.handle("create a text file named fresh.txt").kind == "executed"
    edit = app.handle("write hello in fresh.txt")
    assert edit.kind == "needs_approval"
    assert app.approve(edit.turn_id, edit.digest).report.succeeded
    for _ in range(2):
        assert app.undo_last(confirmed=True)[0].status == "undone"
    assert not (root / "fresh.txt").exists()
