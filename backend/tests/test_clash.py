import os
import shutil
from datetime import date
from pathlib import Path

import pytest

from backend.execution.engine import Tools
from backend.nlp.confidence import Confidence
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.tools.filesystem import files
from backend.tools.filesystem.naming import free_name


# ------------------------------------------------------------------ naming
def test_free_names(tmp_path):
    assert free_name(tmp_path, "a.pdf") == "a.pdf"
    (tmp_path / "a.pdf").write_text("x")
    assert free_name(tmp_path, "a.pdf") == "a (2).pdf"
    (tmp_path / "a (2).pdf").write_text("x")
    assert free_name(tmp_path, "a.pdf") == "a (3).pdf"
    (tmp_path / "noext").write_text("x")
    assert free_name(tmp_path, "noext") == "noext (2)"
    (tmp_path / "dir.d").mkdir()
    assert free_name(tmp_path, "dir.d") == "dir (2).d"


# ------------------------------------------------------- whole conversations
class Fake:
    def predict(self, text):
        intent = "MOVE" if text.lower().startswith("move") else "UNSUPPORTED"
        return Confidence(intent, 0.95, "UNSUPPORTED", 0.9)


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
    (e.inbox / "a.pdf").write_bytes(b"new-a")
    (e.inbox / "b.pdf").write_bytes(b"new-b")
    (e.archive / "a.pdf").write_bytes(b"old-a")
    policy = PathPolicy(SecurityConfig(allowed_roots=(e.root,), protected_paths=(),
                                       default_scope=e.root))
    bin_dir = base / "bin"
    tools = Tools(move_to_recycle_bin=lambda p: files.move_to_recycle_bin(
        p, trash=lambda x: shutil.move(x, str(bin_dir / Path(x).name))))
    e.assistant = Assistant(Fake(), policy, journal_dir=base / "journal",
                            backup_dir=base / "bak", tools=tools, today=lambda: date(2026, 10, 28))
    e.bin = bin_dir
    return e


MOVE = "move all PDFs in Inbox to Archive"


def ask_clash(env):
    turn = env.assistant.handle(MOVE)
    assert turn.kind == "name_clash", turn.message
    return turn


def test_a_clash_is_a_question_not_a_dead_end(env):
    turn = ask_clash(env)
    assert turn.clash.count == 1
    item = turn.clash.clashes[0]
    assert item.source == str(env.inbox / "a.pdf") and item.existing == str(env.archive / "a.pdf")
    assert (item.existing_size, item.source_size) == (5, 5) and item.suggested_name == "a (2).pdf"
    assert (env.archive / "a.pdf").read_bytes() == b"old-a"          # nothing was touched


def test_keep_both_saves_under_a_free_name(env):
    turn = ask_clash(env)
    ask = env.assistant.resolve_clash(turn.turn_id, "keep_both")
    assert ask.kind == "needs_approval" and "a (2).pdf" in ask.message
    assert (env.inbox / "a.pdf").exists()                             # still nothing moved
    done = env.assistant.approve(ask.turn_id, ask.digest)
    assert done.report.succeeded
    assert (env.archive / "a.pdf").read_bytes() == b"old-a"
    assert (env.archive / "a (2).pdf").read_bytes() == b"new-a"
    assert (env.archive / "b.pdf").read_bytes() == b"new-b"


def test_replace_sends_the_old_file_to_the_recycle_bin_after_approval(env):
    turn = ask_clash(env)
    ask = env.assistant.resolve_clash(turn.turn_id, "replace")
    assert ask.kind == "needs_approval"
    assert "DESTRUCTIVE" in ask.message and "Recycle Bin" in ask.message
    assert (env.archive / "a.pdf").read_bytes() == b"old-a"           # not yet
    assert env.assistant.approve(ask.turn_id, "0" * 64).kind == "error"
    assert (env.archive / "a.pdf").read_bytes() == b"old-a"
    done = env.assistant.approve(ask.turn_id, ask.digest)
    assert done.report.succeeded
    assert (env.archive / "a.pdf").read_bytes() == b"new-a"
    assert (env.bin / "a.pdf").read_bytes() == b"old-a"               # the old one is recoverable
    assert not (env.inbox / "a.pdf").exists()


def test_replace_is_ordered_bin_first_then_move(env):
    turn = ask_clash(env)
    ask = env.assistant.resolve_clash(turn.turn_id, "replace")
    actions = [o.action for o in ask.prepared.operations]
    assert actions.index("move_to_recycle_bin") < actions.index("move_file")
    assert [o.risk for o in ask.prepared.operations if o.action == "move_to_recycle_bin"] == ["destructive"]


def test_cancel_changes_nothing(env):
    turn = ask_clash(env)
    assert env.assistant.resolve_clash(turn.turn_id, "cancel").kind == "rejected"
    assert (env.archive / "a.pdf").read_bytes() == b"old-a" and (env.inbox / "a.pdf").exists()
    assert env.assistant.resolve_clash(turn.turn_id, "keep_both").kind == "error"   # the question is gone


def test_bad_answers_are_refused_and_the_question_stays_open(env):
    turn = ask_clash(env)
    for bad in ("overwrite", "", None, 1, "REPLACE"):
        assert env.assistant.resolve_clash(turn.turn_id, bad).kind == "error"
    assert env.assistant.resolve_clash(turn.turn_id, "keep_both").kind == "needs_approval"


def test_a_clash_that_appears_after_the_answer_asks_again(env):
    turn = ask_clash(env)
    (env.archive / "b.pdf").write_bytes(b"old-b")                    # a NEW clash after the question
    again = env.assistant.resolve_clash(turn.turn_id, "keep_both")
    assert again.kind == "name_clash" and again.clash.count == 1
    assert again.clash.clashes[0].existing == str(env.archive / "b.pdf")


def test_one_answer_covers_every_clash_that_was_shown(env):
    (env.archive / "b.pdf").write_bytes(b"old-b")
    turn = env.assistant.handle(MOVE)
    assert turn.kind == "name_clash" and turn.clash.count == 2
    ask = env.assistant.resolve_clash(turn.turn_id, "keep_both")
    done = env.assistant.approve(ask.turn_id, ask.digest)
    assert done.report.succeeded
    assert sorted(p.name for p in env.archive.iterdir()) == ["a (2).pdf", "a.pdf", "b (2).pdf", "b.pdf"]


def test_a_clash_with_a_folder_cannot_be_replaced(env):
    (env.inbox / "a.pdf").unlink()
    (env.archive / "a.pdf").unlink()
    (env.archive / "a.pdf").mkdir()
    (env.inbox / "a.pdf").write_bytes(b"x")
    turn = env.assistant.handle("move a.pdf from Inbox to Archive")
    assert turn.kind == "name_clash" and turn.clash.clashes[0].existing_is_dir
    result = env.assistant.resolve_clash(turn.turn_id, "replace")
    assert result.kind == "blocked" and "folder" in result.message
    assert (env.archive / "a.pdf").is_dir()


def test_files_changing_after_the_choice_invalidate_the_approval(env):
    turn = ask_clash(env)
    ask = env.assistant.resolve_clash(turn.turn_id, "replace")
    (env.archive / "a.pdf").write_bytes(b"someone edited this")     # the file you were shown changed
    result = env.assistant.approve(ask.turn_id, ask.digest)
    assert result.kind == "error" and "changed" in result.message
    assert (env.archive / "a.pdf").read_bytes() == b"someone edited this"
    assert (env.inbox / "a.pdf").exists() and not any(env.bin.iterdir())


def test_a_question_expires(env):
    now = [1000.0]
    env.assistant._clock = lambda: now[0]
    turn = ask_clash(env)
    now[0] += 301
    assert "no longer waiting" in env.assistant.resolve_clash(turn.turn_id, "replace").message


def test_two_files_heading_for_the_same_name_are_still_refused(env):
    (env.inbox / "sub").mkdir()
    (env.inbox / "sub" / "a.pdf").write_bytes(b"deep")
    (env.archive / "a.pdf").unlink()
    turn = env.assistant.handle("move all PDFs in Inbox including subfolders to Archive")
    assert turn.kind in ("blocked", "needs_approval")
    if turn.kind == "needs_approval":
        pytest.fail("two sources for one destination name must not be approved")


def test_keep_both_can_be_undone(env):
    turn = ask_clash(env)
    ask = env.assistant.resolve_clash(turn.turn_id, "keep_both")
    env.assistant.approve(ask.turn_id, ask.digest)
    outcomes = env.assistant.undo_last(confirmed=True)
    assert all(o.status == "undone" for o in outcomes)
    assert (env.inbox / "a.pdf").read_bytes() == b"new-a" and (env.archive / "a.pdf").read_bytes() == b"old-a"

def test_replacing_more_files_than_can_be_shown_is_refused(env):
    for i in range(9):
        (env.inbox / f"f{i}.pdf").write_bytes(b"new")
        (env.archive / f"f{i}.pdf").write_bytes(b"old")
    turn = env.assistant.handle(MOVE)
    assert turn.kind == "name_clash" and turn.clash.count > turn.clash.shown
    refused = env.assistant.resolve_clash(turn.turn_id, "replace")
    assert refused.kind == "error" and "can't" in refused.message.lower()
    assert not any(env.bin.iterdir())                                   # nothing was recycled
    assert env.assistant.resolve_clash(turn.turn_id, "keep_both").kind == "needs_approval"


def test_a_failed_undo_step_can_be_retried(env):
    turn = ask_clash(env)
    ask = env.assistant.resolve_clash(turn.turn_id, "keep_both")
    env.assistant.approve(ask.turn_id, ask.digest)
    (env.inbox / "a.pdf").write_bytes(b"someone's new file")            # blocks undoing a.pdf
    first = env.assistant.undo_last(confirmed=True)
    assert sorted(o.status for o in first) == ["failed", "undone"]
    assert len(env.assistant.undo_preview()) == 1                       # only the failed one is kept
    (env.inbox / "a.pdf").unlink()
    again = env.assistant.undo_last(confirmed=True)
    assert [o.status for o in again] == ["undone"]
    assert env.assistant.undo_preview() == []
    assert (env.inbox / "a.pdf").read_bytes() == b"new-a"

def test_a_question_pushed_out_by_newer_ones_says_why(env):
    first = env.assistant.handle(MOVE)
    assert first.kind == "name_clash"
    for _ in range(11):
        env.assistant.handle(MOVE)
    gone = env.assistant.resolve_clash(first.turn_id, "keep_both")
    assert gone.kind == "error" and "too many were waiting" in gone.message
def test_skip_leaves_that_file_alone_and_moves_the_others(env):
    turn = ask_clash(env)
    ask = env.assistant.resolve_clash(turn.turn_id, "skip")
    assert ask.kind == "needs_approval"
    assert [Path(o.source).name for o in ask.prepared.operations] == ["b.pdf"]
    done = env.assistant.approve(ask.turn_id, ask.digest)
    assert done.report.succeeded
    assert (env.inbox / "a.pdf").read_bytes() == b"new-a"          # skipped: still in Inbox
    assert (env.archive / "a.pdf").read_bytes() == b"old-a"        # and the old one is untouched
    assert (env.archive / "b.pdf").exists() and not (env.inbox / "b.pdf").exists()


def test_skipping_everything_changes_nothing_and_says_so(env):
    (env.inbox / "b.pdf").unlink()
    turn = ask_clash(env)
    result = env.assistant.resolve_clash(turn.turn_id, "skip")
    assert result.kind == "rejected" and "nothing was changed" in result.message.lower()
    assert (env.inbox / "a.pdf").exists() and (env.archive / "a.pdf").read_bytes() == b"old-a"


def test_choices_can_differ_per_file(env):
    (env.archive / "b.pdf").write_bytes(b"old-b")
    turn = env.assistant.handle(MOVE)
    assert turn.kind == "name_clash" and turn.clash.count == 2
    order = [c.existing for c in turn.clash.clashes]
    modes = ["replace" if p.endswith("a.pdf") else "skip" for p in order]
    ask = env.assistant.resolve_clash(turn.turn_id, "keep_both", modes)
    env.assistant.approve(ask.turn_id, ask.digest)
    assert (env.archive / "a.pdf").read_bytes() == b"new-a" and (env.bin / "a.pdf").read_bytes() == b"old-a"
    assert (env.inbox / "b.pdf").exists() and (env.archive / "b.pdf").read_bytes() == b"old-b"


def test_bad_per_file_choices_are_refused_and_the_question_stays_open(env):
    turn = ask_clash(env)
    for bad in (["overwrite"], ["replace", "replace", "replace"], "replace", [1]):
        assert env.assistant.resolve_clash(turn.turn_id, "keep_both", bad).kind == "error"
    assert env.assistant.resolve_clash(turn.turn_id, "skip").kind != "error"


def test_replace_can_never_reach_files_that_were_not_shown(env):
    for i in range(9):
        (env.inbox / f"f{i}.pdf").write_bytes(b"new")
        (env.archive / f"f{i}.pdf").write_bytes(b"old")
    turn = env.assistant.handle(MOVE)
    assert turn.clash.count > turn.clash.shown
    refused = env.assistant.resolve_clash(turn.turn_id, "skip", ["skip"] * 8)
    assert refused.kind != "error"                                   # skip is always allowed
    turn = env.assistant.handle(MOVE)
    hidden_replace = ["skip"] * 8
    result = env.assistant.resolve_clash(turn.turn_id, "replace", hidden_replace)
    assert result.kind == "error" and not any(env.bin.iterdir())