import shutil
from datetime import date
from pathlib import Path

import pytest

from backend.execution.engine import Tools
from backend.nlp.confidence import Confidence
from backend.resolution.memory import FolderMemory, WorkspaceStore
from backend.resolution.resolver import FolderResolver
from backend.security.config import SecurityConfig
from backend.security.errors import SecurityError
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.storage.db import Database
from backend.storage.settings import SettingsStore
from backend.tools.filesystem import files, system


class Fake:
    MAP = {"list": "LIST", "find": "SEARCH", "move": "MOVE", "delete": "DELETE", "open": "OPEN"}

    def predict(self, text):
        return Confidence(self.MAP.get(text.split()[0].lower(), "UNSUPPORTED"), 0.95,
                          "UNSUPPORTED", 0.9)


class Env:
    pass


@pytest.fixture
def env(tmp_path):
    base = tmp_path.resolve()
    e = Env()
    e.base = base
    e.docs, e.dl = base / "Documents", base / "Downloads"
    e.ws_archive, e.dl_archive = e.docs / "Proj" / "Archive", e.dl / "Archive"
    e.backup = e.docs / "Backup"
    for d in (e.ws_archive, e.dl_archive, e.backup, e.dl / "Invoices", base / "bin"):
        d.mkdir(parents=True)
    (e.ws_archive / "report.pdf").write_bytes(b"x" * 10)
    (e.ws_archive / "old.pdf").write_bytes(b"x" * 5)
    (e.dl_archive / "report.pdf").write_bytes(b"x" * 20)
    (e.dl / "Invoices" / "inv.pdf").write_bytes(b"x" * 3)
    policy = PathPolicy(SecurityConfig(allowed_roots=(e.docs, e.dl), protected_paths=(),
                                       default_scope=e.dl))
    db = Database(base / "app.db")
    e.resolver = FolderResolver(policy, FolderMemory(db, SettingsStore(db)), WorkspaceStore(db))
    bin_dir = base / "bin"
    tools = Tools(
        open_path=lambda p: system.open_path(p, opener=lambda x: None),
        move_to_recycle_bin=lambda p: files.move_to_recycle_bin(
            p, trash=lambda x: shutil.move(x, str(bin_dir / Path(x).name))))
    e.now = [1000.0]
    e.assistant = Assistant(Fake(), policy, journal_dir=base / "journal", backup_dir=base / "bak",
                            tools=tools, resolver=e.resolver, clock=lambda: e.now[0],
                            today=lambda: date(2026, 10, 28))
    return e


def idx(turn, path):
    return [c.path for c in turn.choice.candidates].index(str(path))


def test_a_unique_name_just_works(env):
    turn = env.assistant.handle("list files in Invoices")
    assert turn.kind == "executed" and "inv.pdf" in turn.message


def test_a_conflict_asks_then_runs_then_remembers(env):
    turn = env.assistant.handle("list files in Archive")
    assert turn.kind == "choose_folder" and turn.report is None
    assert turn.choice.kind == "conflict" and len(turn.choice.candidates) == 2
    done = env.assistant.choose(turn.turn_id, idx(turn, env.dl_archive))
    assert done.kind == "executed" and str(env.dl_archive / "report.pdf") in done.message
    assert env.resolver.memory.lookup("archive") == str(env.dl_archive)
    again = env.assistant.handle("list files in Archive")      # remembered: no question
    assert again.kind == "executed" and str(env.dl_archive / "report.pdf") in again.message


def test_a_move_by_folder_name_needs_approval_after_the_choice(env):
    turn = env.assistant.handle("move report.pdf from Archive to Backup")
    assert turn.kind == "choose_folder"
    ask = env.assistant.choose(turn.turn_id, idx(turn, env.dl_archive))
    assert ask.kind == "needs_approval" and str(env.dl_archive / "report.pdf") in ask.message
    assert (env.dl_archive / "report.pdf").exists()            # nothing happened yet
    done = env.assistant.approve(ask.turn_id, ask.digest)
    assert done.kind == "executed" and (env.backup / "report.pdf").exists()
    assert not (env.dl_archive / "report.pdf").exists()


def test_a_delete_by_folder_name_still_needs_approval(env):
    turn = env.assistant.handle("delete report.pdf in Archive")
    ask = env.assistant.choose(turn.turn_id, idx(turn, env.dl_archive))
    assert ask.kind == "needs_approval" and "DESTRUCTIVE" in ask.message
    assert (env.dl_archive / "report.pdf").exists()
    assert env.assistant.approve(ask.turn_id, "0" * 64).kind == "error"
    assert (env.dl_archive / "report.pdf").exists()
    assert env.assistant.approve(ask.turn_id, ask.digest).kind == "executed"
    assert not (env.dl_archive / "report.pdf").exists()


def test_a_remembered_choice_never_skips_approval_for_a_delete(env):
    env.resolver.memory.remember("archive", str(env.dl_archive))
    turn = env.assistant.handle("delete report.pdf in Archive")
    assert turn.kind == "needs_approval" and (env.dl_archive / "report.pdf").exists()
    assert "your earlier choice" in turn.message                # the card says how it was resolved


def test_resolution_notes_appear_in_the_approval(env):
    turn = env.assistant.handle("move inv.pdf from Invoices to Backup")
    assert turn.kind == "needs_approval"
    notes = " ".join(turn.prepared.notes)
    assert "Invoices" in notes and "Backup" in notes and "Folder" in turn.message


def test_two_unclear_names_are_asked_one_at_a_time(env):
    (env.dl / "Backup").mkdir()
    first = env.assistant.handle("move report.pdf from Archive to Backup")
    assert first.kind == "choose_folder" and first.choice.name == "Archive"
    second = env.assistant.choose(first.turn_id, idx(first, env.dl_archive))
    assert second.kind == "choose_folder" and second.choice.name == "Backup"
    final = env.assistant.choose(second.turn_id, idx(second, env.backup))
    assert final.kind == "needs_approval"
    assert env.resolver.memory.lookup("archive") and env.resolver.memory.lookup("backup")


def test_a_close_name_is_a_question_never_an_answer(env):
    turn = env.assistant.handle("list files in Archve")
    assert turn.kind == "choose_folder" and turn.choice.kind == "uncertain" and turn.report is None
    done = env.assistant.choose(turn.turn_id, idx(turn, env.ws_archive))
    assert done.kind == "executed" and "old.pdf" in done.message
    again = env.assistant.handle("list files in Archve")        # the typo you resolved is remembered
    assert again.kind == "executed" and "old.pdf" in again.message


def test_rejecting_or_ignoring_the_question_changes_nothing(env):
    turn = env.assistant.handle("list files in Archive")
    env.assistant.reject(turn.turn_id)
    assert env.assistant.choose(turn.turn_id, 0).kind == "error"
    assert env.resolver.memory.lookup("archive") is None


def test_bad_answers_are_refused_and_the_question_stays_open(env):
    turn = env.assistant.handle("list files in Archive")
    for bad in (9, -1, True, "1", None):
        assert env.assistant.choose(turn.turn_id, bad).kind == "error"
    assert env.assistant.choose(turn.turn_id, idx(turn, env.ws_archive)).kind == "executed"


def test_a_question_expires(env):
    turn = env.assistant.handle("list files in Archive")
    env.now[0] += 301
    assert "no longer waiting" in env.assistant.choose(turn.turn_id, 0).message


def test_a_folder_deleted_before_the_answer_is_refused(env):
    turn = env.assistant.handle("list files in Archive")
    shutil.rmtree(env.dl_archive)
    result = env.assistant.choose(turn.turn_id, idx(turn, env.dl_archive))
    assert result.kind == "error" and "doesn't exist" in result.message
    assert env.resolver.memory.lookup("archive") is None


def test_a_stale_remembered_folder_is_forgotten(env):
    env.resolver.memory.remember("archive", str(env.dl_archive))
    shutil.rmtree(env.dl_archive)
    turn = env.assistant.handle("list files in Archive")
    assert turn.kind == "executed" and "old.pdf" in turn.message   # one left: automatic
    assert env.resolver.memory.lookup("archive") is None


def test_a_waiting_question_does_not_block_other_requests(env):
    turn = env.assistant.handle("list files in Archive")
    assert env.assistant.handle("list files in Invoices").kind == "executed"
    assert env.assistant.choose(turn.turn_id, 0).kind == "executed"


def test_full_paths_never_ask(env):
    turn = env.assistant.handle(f"list files in {env.dl_archive}")
    assert turn.kind == "executed" and turn.choice is None


def test_the_workspace(env):
    a = env.assistant
    assert a.workspace_info() == {"available": True, "path": None, "valid": False}
    info = a.set_workspace(str(env.docs / "Proj"))
    assert info["valid"] is True and info["path"] == str(env.docs / "Proj")
    turn = a.handle("list files in Archive")                    # workspace first: no question
    assert turn.kind == "executed" and "old.pdf" in turn.message
    shutil.rmtree(env.docs / "Proj")
    assert a.workspace_info()["valid"] is False
    assert a.handle("list files in Archive").kind == "executed"  # only one Archive is left
    assert a.set_workspace(None)["path"] is None


def test_workspace_validation(env):
    outside = env.base / "Outside"
    outside.mkdir()
    a_file = env.dl / "Invoices" / "inv.pdf"
    for bad in ("relative\\path", "C:\\", "D:\\..\\x", str(outside), str(a_file),
                str(env.dl / "Missing")):
        with pytest.raises(SecurityError):
            env.assistant.set_workspace(bad)
    assert env.assistant.workspace_info()["path"] is None


def test_forgetting_remembered_folders(env):
    turn = env.assistant.handle("list files in Archive")
    env.assistant.choose(turn.turn_id, 0)
    assert env.assistant.forget_folders() == 1
    assert env.assistant.handle("list files in Archive").kind == "choose_folder"