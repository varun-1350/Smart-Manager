import hashlib
import os
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import maintenance
from backend.api.app import create_app
from backend.execution.file_journal import FileJournal
from backend.execution.prepare import Operation
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.storage.db import Database
from backend.storage.settings import SettingsStore

DAY = 86400.0
NOW = 1_800_000_000.0
TOKEN = "t" * 32
H = {"X-Session-Token": TOKEN}


def age(path, days):
    stamp = NOW - days * DAY
    os.utime(path, (stamp, stamp))


class Env:
    pass


@pytest.fixture
def env(tmp_path):
    e = Env()
    e.journals, e.backups, e.work = tmp_path / "journal", tmp_path / "backups", tmp_path / "work"
    for d in (e.journals, e.backups, e.work):
        d.mkdir()
    e.counter = 0

    def finished(days):
        e.counter += 1
        j = FileJournal(e.journals)
        j.start(f"p{e.counter}", "d", [])
        j.finish("completed")
        age(j.path, days)
        return j.path

    def interrupted(days, text="hello", name="notes.txt"):
        e.counter += 1
        src = e.work / name
        src.write_text(text)
        op = Operation("t1", "edit_text_file", str(src), None, {"operation": "append", "text": "x"}, "high")
        j = FileJournal(e.journals)
        j.start(f"p{e.counter}", "d", [op])
        j.before(0, op)
        age(j.path, days)
        return j.path, f"{hashlib.sha256(text.encode()).hexdigest()[:16]}-{name}.bak"

    def backup(name, days, data=b"x"):
        path = e.backups / name
        path.write_bytes(data)
        age(path, days)
        return path

    e.finished, e.interrupted, e.backup = finished, interrupted, backup
    return e


def plan(env, days=30, **kw):
    return maintenance.plan_cleanup(env.journals, env.backups, days, now=NOW, **kw)


def names(p):
    return sorted(os.path.basename(i.path) for i in p.items)


# --------------------------------------------------------------------- planning
def test_only_old_finished_journals_are_deleted(env):
    old, recent = env.finished(100), env.finished(5)
    stuck, _ = env.interrupted(400)
    p = plan(env, 30)
    assert names(p) == [old.name]
    assert p.protected == 1                                   # the interrupted one, however old
    assert recent.exists() and stuck.exists()


def test_the_journal_you_could_still_undo_is_kept(env):
    mine, other = env.finished(100), env.finished(100)
    p = plan(env, 30, keep_journals={mine.name})
    assert names(p) == [other.name] and p.protected == 1


def test_unreadable_journals_are_left_alone_and_counted(env):
    (env.journals / "broken.jsonl").write_text("not json\n")
    age(env.journals / "broken.jsonl", 500)
    p = plan(env, 30)
    assert p.items == [] and p.unreadable == 1


def test_old_backups_go_but_the_ones_recovery_needs_stay(env):
    _, needed = env.interrupted(100, text="hello")
    env.backup(needed, 100)
    env.backup("aaaaaaaaaaaaaaaa-old.txt.bak", 100)
    env.backup("bbbbbbbbbbbbbbbb-new.txt.bak", 3)
    env.backup("undo-me.txt.bak", 100)
    p = plan(env, 30, extra_undo_steps=[{"op": "restore_backup", "backup": str(env.backups / "undo-me.txt.bak")}])
    assert names(p) == ["aaaaaaaaaaaaaaaa-old.txt.bak"]
    assert p.protected == 2 + 1                               # the interrupted journal + 2 needed backups - overlap check below


def test_other_files_and_folders_are_ignored(env):
    (env.backups / "readme.txt").write_text("x")
    age(env.backups / "readme.txt", 999)
    (env.backups / "sub").mkdir()
    (env.backups / "sub" / "x.bak").write_bytes(b"x")
    age(env.backups / "sub" / "x.bak", 999)
    assert plan(env, 30).items == []


def test_links_are_never_followed(env, tmp_path):
    target = tmp_path / "elsewhere.bak"
    target.write_bytes(b"precious")
    try:
        os.symlink(target, env.backups / "link.bak")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks aren't permitted here")
    assert plan(env, 30).items == []
    assert target.exists()


def test_the_number_of_days_is_validated(env):
    for bad in (0, 6, 3651, -1, "30", 30.0, None, True):
        with pytest.raises(ValueError):
            plan(env, bad)


def test_missing_folders_are_fine(tmp_path):
    p = maintenance.plan_cleanup(tmp_path / "nope", tmp_path / "nope2", 30, now=NOW)
    assert p.items == [] and p.unreadable == 0
    assert maintenance.usage(tmp_path / "nope", tmp_path / "nope2", None)["journals"] == 0


# ---------------------------------------------------------------------- deleting
def test_deleting_frees_space_and_reports_it(env):
    j = env.finished(100)
    b = env.backup("old.bak", 100, data=b"x" * 2000)
    p = plan(env, 30)
    result = maintenance.apply_cleanup(p, env.journals, env.backups)
    assert result.deleted == 2 and result.freed_bytes >= 2000 and result.failed == []
    assert not j.exists() and not b.exists()


def test_a_file_that_changed_since_the_preview_is_left_alone(env):
    b = env.backup("old.bak", 100)
    p = plan(env, 30)
    b.write_bytes(b"edited after the preview")                # new modification time
    result = maintenance.apply_cleanup(p, env.journals, env.backups)
    assert result.deleted == 0 and result.skipped == 1 and b.exists()


def test_a_vanished_file_is_skipped_not_an_error(env):
    b = env.backup("old.bak", 100)
    p = plan(env, 30)
    b.unlink()
    result = maintenance.apply_cleanup(p, env.journals, env.backups)
    assert result.skipped == 1 and result.failed == []


def test_a_forged_plan_cannot_delete_outside_the_app_folders(env, tmp_path):
    victim = tmp_path / "important.txt"
    victim.write_text("keep")
    forged = maintenance.CleanupPlan(30, [maintenance.Item(str(victim), "backup", 4, victim.stat().st_mtime_ns)])
    result = maintenance.apply_cleanup(forged, env.journals, env.backups)
    assert result.deleted == 0 and result.failed and victim.exists()


def test_a_deletion_error_is_reported_and_the_rest_continue(env, monkeypatch):
    a, b = env.backup("a.bak", 100), env.backup("b.bak", 100)
    real = os.remove

    def flaky(path, *args, **kw):
        if str(path).endswith("a.bak"):
            raise PermissionError("locked")
        return real(path, *args, **kw)

    monkeypatch.setattr(maintenance.os, "remove", flaky)
    result = maintenance.apply_cleanup(plan(env, 30), env.journals, env.backups)
    assert result.deleted == 1 and len(result.failed) == 1 and a.exists() and not b.exists()


# ------------------------------------------------------------------- automatic
def test_auto_cleanup_uses_90_days_and_respects_the_setting(env, tmp_path):
    settings = SettingsStore(Database(tmp_path / "app.db"))
    young, old = env.backup("young.bak", 60), env.backup("old.bak", 120)
    os.utime(young, (time.time() - 60 * DAY,) * 2)
    os.utime(old, (time.time() - 120 * DAY,) * 2)
    settings.set("auto_cleanup", False)
    assert maintenance.auto_cleanup(settings, env.journals, env.backups) is None
    assert young.exists() and old.exists()
    settings.set("auto_cleanup", True)
    result = maintenance.auto_cleanup(settings, env.journals, env.backups)
    assert result.deleted == 1 and young.exists() and not old.exists()


def test_auto_cleanup_never_raises(tmp_path, monkeypatch):
    class Broken:
        def get(self, key):
            raise RuntimeError("database trouble")

    assert maintenance.auto_cleanup(Broken(), tmp_path, tmp_path) is None


# ----------------------------------------------------------- assistant and API
@pytest.fixture
def web(env, tmp_path):
    policy = PathPolicy(SecurityConfig(allowed_roots=(env.work,), protected_paths=(), default_scope=env.work))
    env.db = Database(tmp_path / "app.db")
    env.assistant = Assistant(object(), policy, journal_dir=env.journals, backup_dir=env.backups,
                              history=SimpleNamespace(db=env.db))
    env.client = TestClient(create_app(env.assistant, TOKEN), base_url="http://127.0.0.1")
    return env

def test_the_assistant_protects_the_undo_it_could_still_perform(web):
    from backend.execution.report import OperationOutcome
    src = web.work / "n.txt"
    src.write_text("x")
    op = Operation("t1", "edit_text_file", str(src), None, {"operation": "append", "text": "x"}, "high")
    backup = web.backups / "undo-me.bak"
    backup.write_bytes(b"x")
    age(backup, 100)
    j = FileJournal(web.journals)
    j.start("p", "d", [op])
    j.before(0, op)
    j.after(0, op, OperationOutcome(0, "t1", "edit_text_file", "d", "done", "ok",
                                    undo={"op": "restore_backup", "path": str(src),
                                          "backup": str(backup), "expected_sha256": "0" * 64}))
    j.finish("completed")
    age(j.path, 100)
    info = web.assistant.storage_info(30)
    assert info["cleanup"] == {"journals": 0, "backups": 0, "bytes": 0, "kept_needed": 2, "unreadable": 0}
    assert info["usage"]["journals"] == 1 and info["usage"]["backups"] == 1
    assert info["usage"]["database_bytes"] > 0

    # Startup cleanup must also preserve a reused backup older than 90 days.
    os.utime(backup, (time.time() - 120 * DAY,) * 2)
    os.utime(j.path, (time.time() - 120 * DAY,) * 2)
    maintenance.auto_cleanup({"auto_cleanup": True}, web.journals, web.backups)
    assert backup.exists() and j.path.exists()

def test_the_endpoints_need_the_token(web):
    assert web.client.get("/api/maintenance").status_code == 401
    assert web.client.post("/api/maintenance/run", json={"days": 30, "confirm": True}).status_code == 401


def test_preview_and_cleanup_over_http(web):
    old = web.finished(100)
    web.finished(2)
    data = web.client.get("/api/maintenance?days=30", headers=H).json()
    assert data["days"] == 30 and data["cleanup"]["journals"] == 1 and data["usage"]["journals"] == 2
    assert web.client.post("/api/maintenance/run", json={"days": 30, "confirm": False}, headers=H).status_code == 400
    assert old.exists()
    out = web.client.post("/api/maintenance/run", json={"days": 30, "confirm": True, "revision": data["revision"]}, headers=H).json()
    assert out["deleted"] == 1 and not old.exists()


@pytest.mark.parametrize("query", ["days=3", "days=4000", "days=abc"])
def test_bad_preview_days_are_rejected(web, query):
    assert web.client.get(f"/api/maintenance?{query}", headers=H).status_code == 422


@pytest.mark.parametrize("body", [{"days": 3, "confirm": True}, {"days": "30", "confirm": True},
                                  {"days": 30}, {"confirm": True}, {"days": 30, "confirm": True, "x": 1}])
def test_bad_cleanup_bodies_are_rejected(web, body):
    assert web.client.post("/api/maintenance/run", json=body, headers=H).status_code == 422
