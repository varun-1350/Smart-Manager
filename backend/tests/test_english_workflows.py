"""English workflows with the shipped model and real files confined to pytest's temp tree."""
import os
import zipfile
from pathlib import Path

import pytest

from backend.execution.engine import Tools
from backend.nlp.intent_classifier import IntentClassifier
from backend.nlp.english import ALIASES, normalize_action
from backend.nlp.pipeline import analyze
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.tools.filesystem.files import move_to_recycle_bin, copy_file, Cancelled


@pytest.fixture(scope="module")
def model():
    return IntentClassifier.load()


@pytest.fixture
def workspace(tmp_path, model):
    root = tmp_path / "Work"
    inbox = root / "Inbox"
    archive = root / "Archive"
    trash = tmp_path / "bin"
    for path in (inbox, archive, trash):
        path.mkdir(parents=True)
    (inbox / "notes.txt").write_text("hello")
    (inbox / "plan.txt").write_text("short")
    (inbox / "project plan.txt").write_text("long")
    for i, name in enumerate(("alpha.pdf", "second.pdf", "third.pdf", "other.pdf")):
        p = inbox / name
        p.write_bytes(b"same" if i < 3 else b"diff")
        os.utime(p, (1700000000 + i, 1700000000 + i))
    policy = PathPolicy(SecurityConfig((inbox, archive), (), inbox))
    tools = Tools(move_to_recycle_bin=lambda p: move_to_recycle_bin(
        p, trash=lambda src: Path(src).rename(trash / Path(src).name)))
    return Assistant(model, policy, tmp_path / "logs", tmp_path / "bak", tools=tools), inbox, archive, trash


@pytest.mark.parametrize("command", ["copy project plan.txt to Archive", 'copy "project plan.txt" into Archive'])
def test_copy_requires_approval_and_can_undo(workspace, command):
    app, src, dst, _ = workspace
    t = app.handle(command)
    assert t.kind == "needs_approval" and not list(dst.iterdir())
    assert app.approve(t.turn_id, t.digest).report.succeeded
    assert (dst / "project plan.txt").read_text() == "long"
    assert (src / "project plan.txt").read_text() == "long"
    assert app.undo_last(confirmed=True)[0].status == "undone"
    assert not list(dst.iterdir())


def test_copy_respects_existing_and_edited_destination(workspace):
    app, src, dst, _ = workspace
    query = "copy notes.txt to Archive"
    t = app.handle(query)
    assert app.approve(t.turn_id, t.digest).report.succeeded
    (dst / "notes.txt").write_text("revised")
    assert app.undo_last(confirmed=True)[0].status == "failed"
    assert app.handle(query).kind == "blocked"
    assert (dst / "notes.txt").read_text() == "revised"


def test_interrupted_copy_leaves_no_partial(workspace):
    _, src, dst, _ = workspace
    with pytest.raises(Cancelled):
        copy_file(src / "notes.txt", dst / "notes.txt", cancel=lambda: True)
    assert not list(dst.iterdir())


@pytest.mark.parametrize("suffix,kept", [("", "alpha.pdf"), (" keeping the newest", "third.pdf")])
def test_duplicate_cleanup_preserves_one_and_skips_equal_sizes(workspace, suffix, kept):
    app, src, _, trash = workspace
    t = app.handle("delete duplicate PDFs in Inbox" + suffix)
    assert t.kind == "needs_approval" and not list(trash.iterdir())
    assert all(kept in " ".join(o.warnings) for o in t.prepared.operations)
    assert app.approve(t.turn_id, t.digest).report.succeeded
    assert {p.name for p in src.glob("*.pdf")} == {kept, "other.pdf"}
    assert len(list(trash.iterdir())) == 2


def test_keeper_changes_invalidate_approval(workspace):
    app, src, _, trash = workspace
    t = app.handle("delete duplicate PDFs in Inbox")
    (src / "alpha.pdf").write_bytes(b"gone")
    assert app.approve(t.turn_id, t.digest).kind == "error"
    assert not list(trash.iterdir())


@pytest.mark.parametrize("text", [
    "don't copy notes.txt to Archive", "delete duplicates in Inbox if they aren't important",
    "delete duplicate PDFs in Inbox except missing.pdf", "copy notes.txt to Archive Folder",
    "delete notes.txt if it is empty", "delete notes.txt if it is over 5 bytes",
    "delete PDFs in Inbox except alpha.pdf and missing.pdf",
    "delete line 60 of notes.txt",
])
def test_no_unintended_operation(workspace, text):
    app, src, dst, trash = workspace
    assert app.handle(text).kind in ("blocked", "clarify", "error", "unsupported")
    assert not list(dst.iterdir()) and not list(trash.iterdir())


def test_multiple_exclusions(workspace):
    app, src, _, _ = workspace
    t = app.handle("delete PDFs in Inbox except alpha.pdf and other.pdf")
    assert t.kind == "needs_approval"
    assert {Path(o.source).name for o in t.prepared.operations} == {"second.pdf", "third.pdf"}


def test_specific_edit_prompt(workspace):
    app, src, _, _ = workspace
    t = app.handle("I want to edit notes.txt")
    assert t.kind == "clarify" and "append" in t.message and "replace" in t.message
    assert (src / "notes.txt").read_text() == "hello"


def test_copy_tree_includes_empty_folders_and_undo(workspace):
    app, src, dst, _ = workspace
    tree = src / "Family Albums"
    (tree / "empty").mkdir(parents=True)
    (tree / "nested").mkdir()
    (tree / "nested" / "image.jpg").write_bytes(b"test")
    t = app.handle("copy folder Family Albums to Archive")
    assert t.kind == "needs_approval", t.message
    assert len(t.prepared.operations) == 4 and not list(dst.iterdir())
    result = app.approve(t.turn_id, t.digest)
    assert result.report.succeeded, result.message
    assert (dst / tree.name / "nested/image.jpg").read_bytes() == b"test"
    assert (dst / tree.name / "empty").is_dir()
    assert app.handle("copy folder Family Albums to Archive").kind == "blocked"
    assert all(o.status == "undone" for o in app.undo_last(confirmed=True))
    assert not list(dst.iterdir()) and tree.exists()


def test_tree_changed_after_preview(workspace):
    app, src, dst, _ = workspace
    tree = src / "Photos"
    tree.mkdir()
    t = app.handle("copy folder Photos to Archive")
    assert t.kind == "needs_approval", t.message
    (tree / "new.txt").write_text("added")
    assert app.approve(t.turn_id, t.digest).kind == "error"
    assert not list(dst.iterdir())
    (tree / "program.exe").write_bytes(b"")
    assert app.handle("copy folder Photos to Archive").kind == "blocked"


@pytest.mark.parametrize("choice", ["second.pdf", '"second.pdf"', "the newest", "the first"])
def test_keeper_modes(workspace, choice):
    app, src, dst, trash = workspace
    t = app.handle("delete duplicate PDFs in Inbox keeping " + choice)
    assert t.kind == "needs_approval", t.message
    assert app.approve(t.turn_id, t.digest).report.succeeded
    kept = {"the newest":"third.pdf","the first":"alpha.pdf"}.get(choice,"second.pdf")
    assert {p.name for p in src.glob("*.pdf")} == {kept, "other.pdf"}


def test_missing_keeper_never_deletes(workspace):
    app, src, dst, trash = workspace
    assert app.handle("delete duplicate PDFs in Inbox keeping missing.pdf").kind == "blocked"
    assert not list(trash.iterdir())


def test_grouped_selection_and_preview(workspace):
    app, src, dst, _ = workspace
    t = app.handle('copy files from Inbox to Archive if (extension is pdf or size > 6 bytes) and not name starts with "s"')
    assert t.kind == "needs_approval", t.message
    assert {Path(o.source).name for o in t.prepared.operations} == {"alpha.pdf","third.pdf","other.pdf"}


@pytest.mark.parametrize("expr", ["(empty or name is alpha.pdf", "under 5 bytes and", "important", "not ()"])
def test_malformed_conditions_stop(workspace, expr):
    app, src, dst, _ = workspace
    assert app.handle("delete PDFs in Inbox if " + expr).kind == "clarify"


def test_tree_copy_limit_counts_root(workspace):
    app, src, dst, _ = workspace
    tree = src / "Albums"
    tree.mkdir()
    for i in range(200):
        (tree / f"photo{i}.jpg").touch()
    t = app.handle("copy folder Albums to Archive")
    assert t.kind == "blocked" and "200" in t.message
    assert not list(dst.iterdir())


def test_ambiguous_duplicate_name_stops_cleanup(workspace):
    app, src, _, trash = workspace
    (src / "nested").mkdir()
    (src / "nested/alpha.pdf").write_bytes(b"same")
    t = app.handle("delete duplicate PDFs in Inbox including subfolders keeping alpha.pdf")
    assert t.kind == "blocked" and "unique copy" in t.message and not list(trash.iterdir()), t.message


def test_condition_precedence_and_range(workspace):
    app, _, _, _ = workspace
    t = app.handle("copy files from Inbox to Archive where name is notes.txt or "
                   "name starts with a and between 4 bytes and 4 bytes and older than 1 week")
    assert t.kind == "needs_approval", t.message
    assert {Path(o.source).name for o in t.prepared.operations} == {"notes.txt", "alpha.pdf"}


_EXAMPLES = {
    "list": ("files in Inbox", "LIST"),
    "find": ("PDFs in Inbox", "SEARCH"),
    "create": ("a folder named Ideas", "CREATE_FOLDER"),
    "append": ('"transfer then recycle" to notes.txt', "EDIT_TEXT_FILE"),
    "delete": ("notes.txt", "DELETE"),
    "move": ("notes.txt to Archive", "MOVE"),
    "copy": ("notes.txt to Archive", "COPY_FILE"),
    "rename": ("notes.txt to ideas.txt", "RENAME"),
    "open": ("notes.txt", "OPEN"),
    "read": ("notes.txt", "READ_TEXT_FILE"),
    "count": ("files in Inbox", "FILE_INFO"),
}


@pytest.mark.parametrize("verb,phrase", [(v, p) for v, phrases in ALIASES.items() for p in phrases])
def test_aliases_with_model(model, verb, phrase):
    args, intent = _EXAMPLES[verb]
    command = f"Could you please {phrase.upper()} {args}"
    assert normalize_action(command) == f"{verb} {args}"
    result = analyze(command, model)
    assert result.status.value == "ok", result
    assert [clause.intent for clause in result.clauses] == [intent]


@pytest.mark.parametrize("phrase", ["transfer", "get rid of", "recycle", "make a copy of",
                                    "set up", "relabel", "tack on"])
def test_negated_synonyms_do_nothing(workspace, phrase):
    app, src, dst, trash = workspace
    verb = next(v for v, phrases in ALIASES.items() if phrase in phrases)
    t = app.handle(f"Don't {phrase} {_EXAMPLES[verb][0]}")
    assert t.kind in ("blocked", "clarify", "unsupported", "error")
    assert not (src / "Ideas").exists() and (src / "notes.txt").read_text() == "hello"
    assert not list(dst.iterdir()) and not list(trash.iterdir())


def test_synonyms_in_sequence_and_as_data(workspace):
    app, src, dst, _ = workspace
    t = app.handle('add "transfer and recycle" to notes.txt')
    assert t.kind == "needs_approval"
    assert app.approve(t.turn_id, t.digest).report.succeeded
    assert "transfer and recycle" in (src / "notes.txt").read_text()
    (src / "recycle.pdf").touch()
    t = app.handle("look for PDFs in Inbox then transfer them to Archive")
    assert t.kind == "needs_approval", t.message
    assert app.approve(t.turn_id, t.digest).report.succeeded
    assert (dst / "recycle.pdf").exists() and not list(src.glob("*.pdf"))


def test_zip_round_trip_and_undo(workspace):
    app, src, _, _ = workspace
    tree = src / "Family Albums"
    (tree / "empty").mkdir(parents=True)
    (tree / "photos").mkdir()
    (tree / "photos/pic.jpg").write_bytes(b"test data")
    t = app.handle('compress folder "Family Albums" into photos.zip')
    assert t.kind == "needs_approval" and not (src / "photos.zip").exists(), t.message
    done = app.approve(t.turn_id, t.digest)
    assert done.report.succeeded, done.message
    with zipfile.ZipFile(src / "photos.zip") as z:
        assert z.read("Family Albums/photos/pic.jpg") == b"test data"
        assert "Family Albums/empty/" in z.namelist()
    t = app.handle('unpack photos.zip into "Restored Pictures"')
    dest = src / "Restored Pictures"
    assert t.kind == "needs_approval" and not dest.exists(), t.message
    done = app.approve(t.turn_id, t.digest)
    assert done.report.succeeded, done.message
    assert (dest / tree.name / "photos/pic.jpg").read_bytes() == b"test data"
    assert (dest / tree.name / "empty").is_dir()
    assert all(o.status == "undone" for o in app.undo_last(confirmed=True))
    assert not dest.exists() and tree.exists()
    assert all(o.status == "undone" for o in app.undo_last(confirmed=True))
    assert not (src / "photos.zip").exists()


@pytest.mark.parametrize("verb", ["zip", "zip up", "archive", "pack", "create a zip of", "make a zip of"])
def test_compression_aliases_and_stale_preview(workspace, verb):
    app, src, _, _ = workspace
    t = app.handle(verb + " notes.txt")
    assert t.kind == "needs_approval", t.message
    (src / "notes.txt").write_text("changed")
    assert app.approve(t.turn_id, t.digest).kind == "error"
    assert not (src / "notes.zip").exists()


@pytest.mark.parametrize("verb", ["extract", "extract all files from", "unzip", "decompress"])
def test_extract_implicit_directories(workspace, verb):
    app, src, _, _ = workspace
    with zipfile.ZipFile(src / "files.zip", "w") as z:
        z.writestr("nested/readme.txt", "yes")
        z.writestr("nested/data.csv", "test")
    t = app.handle(verb + " files.zip")
    assert t.kind == "needs_approval", t.message
    done = app.approve(t.turn_id, t.digest)
    assert done.report.succeeded, done.message
    assert (src / "files/nested/readme.txt").read_text() == "yes"
    assert app.handle(verb + " files.zip").kind == "blocked"


@pytest.mark.parametrize("member", ["../outside.txt", "/root.txt", "a/../b.txt", "test.exe",
                                    r"folder\file.txt", "CON", "a:stream", ".env", "a//b"])
def test_zip_invalid_paths_stop_before_writing(workspace, member):
    app, src, _, _ = workspace
    with zipfile.ZipFile(src / "files.zip", "w") as z:
        z.writestr("safe.txt", "test")
        z.writestr(member, "test")
    if "\\" in member:
        # The Windows ZIP writer converts backslashes before storing the name.
        raw = src / "files.zip"
        raw.write_bytes(raw.read_bytes().replace(b"folder/file.txt", member.encode()))
    assert app.handle("unzip files.zip").kind == "blocked"
    assert not (src / "files").exists()


@pytest.mark.parametrize("command", ["list the information about file notes.txt", "show metadata for notes.txt",
                                     "get properties of notes.txt", "details of notes.txt"])
def test_full_metadata(workspace, command):
    app, src, _, _ = workspace
    t = app.handle(command)
    assert t.kind == "executed", t.message
    assert all(s in t.message for s in ["Type:", "Size: 5 B", "Created:", "Modified:", "Location:"]), t.message


@pytest.mark.parametrize("command", ["list all files and folders in Inbox with their file sizes",
                                     "display files and directories with sizes in Inbox",
                                     "show everything in Inbox including sizes"])
def test_mixed_sizes(workspace, command):
    app, src, _, _ = workspace
    (src / "Albums/nested").mkdir(parents=True)
    (src / "Albums/nested/pic.jpg").write_bytes(b"abc")
    (src / "Albums/sample.txt").write_bytes(b"123456")
    (src / "Empty").mkdir()
    t = app.handle(command)
    assert t.kind == "executed", t.message
    assert "folder · 9 B" in t.message and "folder · 0 B" in t.message and "5 B" in t.message, t.message
    assert "pic.jpg" not in t.message


def test_zip_existing_destination_and_undo_preserves_edits(workspace):
    app, src, dst, _ = workspace
    t = app.handle("zip project plan.txt")
    assert t.kind == "needs_approval", t.message
    assert app.approve(t.turn_id, t.digest).report.succeeded
    t = app.handle("extract project plan.zip to Archive")
    assert t.kind == "needs_approval", t.message
    assert app.approve(t.turn_id, t.digest).report.succeeded
    output = dst / "project plan.txt"
    assert output.read_text() == "long"
    output.write_text("changed")
    assert app.handle("extract project plan.zip to Archive").kind == "blocked"
    app.undo_last(confirmed=True)
    assert output.read_text() == "changed"
    assert "Type:" in app.handle("show me file information for project plan.txt in Inbox").message


def test_corrupt_zip_and_limits(workspace, monkeypatch):
    from backend.tools.filesystem import archives
    app, src, _, _ = workspace
    path = src / "broken.zip"
    path.write_bytes(b"bad")
    assert app.handle("extract broken.zip").kind == "blocked"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("file.txt", "hello")
    monkeypatch.setattr(archives, "MAX_BYTES", 4)
    assert app.handle("extract broken.zip").kind == "blocked"
    assert app.handle("compress notes.txt").kind == "blocked"
    assert not (src / "broken").exists()


def test_large_mixed_view_and_incomplete_totals(workspace, monkeypatch):
    from backend.tools.filesystem import scan
    app, src, _, _ = workspace
    for n in range(110):
        (src / f"entry-{n:03}.txt").touch()
    sub = src / "More"
    sub.mkdir()
    (sub / "a.txt").write_bytes(b"one")
    (sub / "b.txt").write_bytes(b"two")
    t = app.handle("list files and folders in Inbox")
    assert "entry-109.txt" in t.message and "folder · 6 B" in t.message
    monkeypatch.setattr(scan, "MAX_VISITED", 1)
    assert scan.folder_totals([scan.stat_info(sub)], app.policy)[str(sub)] is None


def test_archive_link_and_changed_input(workspace):
    app, src, _, _ = workspace
    path = src / "bundle.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("safe.txt", "first")
    turn = app.handle("unzip bundle.zip")
    assert turn.kind == "needs_approval"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("safe.txt", "other")
    assert app.approve(turn.turn_id, turn.digest).kind == "error"
    with zipfile.ZipFile(path, "w") as archive:
        link = zipfile.ZipInfo("link")
        link.create_system = 3
        link.external_attr = 0o120777 << 16
        archive.writestr(link, "notes.txt")
    assert app.handle("unzip bundle.zip").kind == "blocked"
    assert not (src / "bundle").exists()
