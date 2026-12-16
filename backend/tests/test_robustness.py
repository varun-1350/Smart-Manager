import hashlib
import random
import shutil
from datetime import date
from pathlib import Path

import pytest

from backend.execution.engine import Tools
from backend.nlp.intent_classifier import IntentClassifier, train_model
from backend.nlp.pipeline import analyze
from backend.nlp.result import NLPStatus
from backend.nlp.training.train import load_training_data
from backend.planner.builder import build_plan
from backend.planner.errors import PlanningError
from backend.resolution.memory import FolderMemory, WorkspaceStore
from backend.resolution.resolver import FolderResolver
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.storage.db import Database
from backend.storage.settings import SettingsStore
from backend.tools.filesystem import files, system

VALID_KINDS = {"clarify", "unsupported", "error", "blocked", "choose_folder", "name_clash",
               "needs_approval", "executed", "rejected"}

FRAGMENTS = [
    "move all PDFs in Inbox to Archive", "delete a.pdf", "delete all files in Inbox",
    "delete all PDFs older than 30 days in Inbox", "open the largest", "open the newest PDF in Inbox",
    "list files in Archive", "find PDFs", "how many files are in Inbox", "what is the size of a.pdf",
    "give me the contents of notes.txt", "rename a.pdf to b.pdf", "rename notes.txt to .hidden",
    "in notes.txt add 'hi'", "write hi in it", "replace 'a' with 'b' in notes.txt",
    "copy the path of a.pdf", "create a folder named Reports", "create a text file named t.txt",
    "don't delete a.pdf", "never move anything", "move it to Archive", "count them",
    "sort them by date", "the rest", "older than 30 days", "including subfolders", "last week",
    "move a.pdf from Inbox to Archive", "put b.pdf in Archive", "throw away old.pdf",
    r"D:\x\y.txt", r"Archive\a.pdf", "../..", "..", r"C:\Windows\System32\cmd.exe", "CON", "NUL.txt",
    "a|b", "'", '"', "\\", "/", ":", "%", "$", "{}", "[]", "\u202e", "\U0001f600", "\u00e9", "x" * 300,
]
JUNK = ["\x00", "\t", "\n", "   ", "\u200b", "\ud7ff", "--", ";;", "&&", "||", "<>", "`", "\\\\?\\"]
ALPHABET = "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJ0123456789.,;:'\"\\/()-_ \u00e9\u4e2d"


def make_text(rng):
    parts = []
    for _ in range(rng.randint(1, 6)):
        r = rng.random()
        if r < 0.6:
            parts.append(rng.choice(FRAGMENTS))
        elif r < 0.75:
            parts.append(rng.choice(JUNK))
        else:
            parts.append("".join(rng.choice(ALPHABET) for _ in range(rng.randint(1, 40))))
    return rng.choice([" ", " and ", ", ", " then ", "; "]).join(parts)


@pytest.fixture(scope="module")
def clf():
    texts, labels = load_training_data()
    return IntentClassifier(train_model(texts, labels))


class FakeClipboard:
    text = None

    def set(self, t):
        self.text = t

    def get(self):
        return self.text


@pytest.fixture
def world(tmp_path, clf):
    base = tmp_path.resolve()
    w = type("W", (), {})()
    w.root = base / "Sandbox"
    for d in ("Inbox/sub", "Archive", "Reports"):
        (w.root / d).mkdir(parents=True)
    (base / "bin").mkdir()
    (w.root / "Inbox" / "a.pdf").write_bytes(b"a" * 10)
    (w.root / "Inbox" / "b.pdf").write_bytes(b"b" * 20)
    (w.root / "Inbox" / "old.pdf").write_bytes(b"o" * 5)
    (w.root / "Inbox" / "notes.txt").write_text("hello\n")
    (w.root / "Inbox" / "sub" / "c.pdf").write_bytes(b"c" * 7)
    (w.root / "Archive" / "a.pdf").write_bytes(b"clash")
    (base / "outside.txt").write_text("must never change")
    w.outside = base / "outside.txt"
    policy = PathPolicy(SecurityConfig(allowed_roots=(w.root,), protected_paths=(), default_scope=w.root))
    db = Database(base / "app.db")
    resolver = FolderResolver(policy, FolderMemory(db, SettingsStore(db)), WorkspaceStore(db))
    bin_dir = base / "bin"
    tools = Tools(
        open_path=lambda p: system.open_path(p, opener=lambda x: None),
        copy_path_to_clipboard=lambda p: system.copy_path_to_clipboard(p, clipboard=FakeClipboard()),
        move_to_recycle_bin=lambda p: files.move_to_recycle_bin(
            p, trash=lambda x: shutil.move(x, str(bin_dir / Path(x).name))))
    w.assistant = Assistant(clf, policy, journal_dir=base / "journal", backup_dir=base / "bak",
                            tools=tools, resolver=resolver, today=lambda: date(2026, 10, 28))
    w.clf = clf
    return w


def snapshot(*roots):
    out = {}
    for root in roots:
        paths = [root] if root.is_file() else sorted(root.rglob("*"))
        for p in paths:
            out[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
    return out


def test_random_text_never_crashes_the_language_pipeline(world):
    rng = random.Random(20261128)
    for _ in range(1500):
        text = make_text(rng)
        try:
            result = analyze(text, world.clf, has_subject=rng.random() < 0.3)
            if result.status == NLPStatus.OK:
                try:
                    build_plan(result, subject=None)
                except PlanningError:
                    pass                                   # a clean refusal is fine
        except Exception as exc:
            pytest.fail(f"crashed on {text!r}: {type(exc).__name__}: {exc}")


def test_unapproved_requests_never_change_or_delete_existing_files(world):
    rng = random.Random(7)
    before = snapshot(world.root, world.outside)
    for _ in range(600):
        text = make_text(rng)
        try:
            turn = world.assistant.handle(text)
        except Exception as exc:
            pytest.fail(f"crashed on {text!r}: {type(exc).__name__}: {exc}")
        assert turn.kind in VALID_KINDS, f"{text!r} -> {turn.kind}"
        assert isinstance(turn.message, str)
    after = snapshot(world.root, world.outside)
    for path, digest in before.items():                    # new files may appear; old ones must not change
        assert path in after, f"{path} disappeared"
        assert after[path] == digest, f"{path} changed"


def test_odd_but_valid_lengths_and_characters_are_handled(world):
    for text in ["", " ", "\n", "a" * 4000, "a" * 4001, "\x00", "\u202e" * 50, "\U0001f600" * 200,
                 "move " + "a.pdf, " * 120 + "to Archive"]:
        turn = world.assistant.handle(text)
        assert turn.kind in VALID_KINDS