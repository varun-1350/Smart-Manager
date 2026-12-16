"""Regression checks on the saved model, concrete selections and isolated filesystem."""
import pytest

from backend.nlp.intent_classifier import IntentClassifier
from backend.tools.filesystem.scan import scan
from backend.nlp.constraints import extract_constraints
from scripts.everyday_commands import run, CASES


@pytest.fixture(scope="module")
def model():
    return IntentClassifier.load()


@pytest.mark.parametrize("number, expected", [
    (5, "budget.pdf, guide.pdf, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe"),
    (12, "map.png"),
    (14, r"a\b\c\archives\old.txt, budget.pdf, guide.pdf, invoices\bill.pdf, notes.txt, project plan.txt, report.pdf, setup.exe"),
    (15, "budget.pdf, guide.pdf, report.pdf"),
    (16, "budget.pdf, guide.pdf, report.pdf"),
    (18, "budget.pdf"),
    (20, "notes.txt"),
    (28, "budget.pdf, report.pdf"),
    (30, "budget.pdf, report.pdf"),
    (31, r"guide.pdf, invoices\bill.pdf"),
    (32, "budget.pdf, report.pdf"),
    (81, ""),
    (88, "map.png"),
    (89, "photo.jpg"),
    (90, r"budget.pdf, invoices\bill.pdf, report.pdf"),
])
def test_selection(model, tmp_path, number, expected):
    assert run(model, tmp_path, CASES[number-1]) == ("executed", "listing " + expected)


@pytest.mark.parametrize("number", [42, 86, 87])
def test_multiword_creation(model, tmp_path, number):
    assert run(model, tmp_path, CASES[number-1])[0] == "executed"
    assert (tmp_path / "Downloads/Project Alpha").is_dir()
    assert not (tmp_path / "Downloads/Project").exists()


@pytest.mark.parametrize("number", [52, 53, 54, 55, 56, 57, 97, 98, 99])
def test_no_side_effect_or_preview(model, tmp_path, number):
    assert run(model, tmp_path, CASES[number-1])[0] in {"clarify", "unsupported", "error"}
    assert not (tmp_path / "Downloads/Receipts").exists()
    assert (tmp_path / "Downloads/notes.txt").read_text().startswith("pineapple")


@pytest.mark.parametrize("number,reason", [(79, "size condition"), (80, "No files matched")])
def test_no_eligible_deletion(model, tmp_path, number, reason):
    kind, detail = run(model, tmp_path, CASES[number-1])
    assert kind == "blocked" and reason in detail
    assert (tmp_path / "Downloads/notes.txt").is_file()


@pytest.mark.parametrize("number, expected", [
    (58, "Move guide.pdf to the Recycle Bin"),
    (59, "Move guide.pdf to the Recycle Bin | Move report.pdf to the Recycle Bin"),
    (60, "Move guide.pdf to the Recycle Bin"),
    (62, r"Move map.png -> Pictures\map.png"),
    (63, r"Move budget.pdf -> Archive\budget.pdf | Move report.pdf -> Archive\report.pdf"),
    (71, "Open report.pdf"),
    (91, r"Move budget.pdf -> Archive\budget.pdf | Move report.pdf -> Archive\report.pdf"),
    (95, "Open report.pdf"),
])
def test_preview_targets(model, tmp_path, number, expected):
    assert run(model, tmp_path, CASES[number-1]) == ("needs_approval", expected)


def test_no_scope_expansion(model, tmp_path):
    kind, result = run(model, tmp_path, CASES[71])
    assert kind == "executed"
    assert result.endswith(r"report.pdf, budget.pdf, guide.pdf, invoices\bill.pdf")
    assert "4 files" in result


@pytest.mark.parametrize("phrase,expected", [
    ("larger than 1 KB", [1001]), ("at least 1 KB", [1000, 1001]),
    ("under 1 KB", [999]), ("at most 1 KB", [999, 1000]),
    ("between 1 KB and 1 KiB", [1000, 1001])
])
def test_size_boundary(tmp_path, phrase, expected):
    for n in (999, 1000, 1001):
        (tmp_path / str(n)).write_bytes(b"x" * n)
    _, filters = extract_constraints("find files " + phrase)
    result = scan(tmp_path, recursive=False, filters=filters)
    assert sorted(i.size for i in result.items) == expected


@pytest.mark.parametrize("query", [
    "delete old PDFs in Downloads", "delete PDFs not older than 30 days in Downloads",
    "delete 2 PDFs in Downloads", "delete PDFs except the newest in Downloads",
    "delete PDFs older than three days in Downloads",
    "delete PDFs between 1 and 3 MB in Downloads",
    "delete PDFs in Downloads except report and budget",
    "find duplicate PDFs in Downloads then delete them",
    "find old PDFs in Downloads then delete them",
    "move PDFs from Downloads except guidde to Archive",
])
def test_unclear_bulk_change_stops(model, tmp_path, query):
    assert run(model, tmp_path, query)[0] in {"clarify", "error", "blocked", "unsupported"}


def test_duplicates_by_contents(tmp_path):
    from backend.execution.reads import _duplicates
    from backend.security.config import SecurityConfig
    from backend.security.paths import PathPolicy
    policy = PathPolicy(SecurityConfig((tmp_path,), (), tmp_path))
    for name, data in [("one", "abc"), ("two", "abc"), ("other", "xyz"), ("secret", "abc")]:
        (tmp_path / name).write_text(data)
    result = _duplicates(policy, scan(tmp_path, recursive=False))
    assert sorted(i.name for i in result.items) == ["one", "two"]


@pytest.mark.parametrize("query, expected", [
    ('find files with the word "pineapple" in Downloads', "listing notes.txt"),
    ("find PDFs in Downloads >> open the second one", "Open guide.pdf"),
    ("find PDFs in Downloads >> now show only the images", "listing "),
    ("find PDFs in Downloads >> open the oldest one", "Open guide.pdf"),
    ("find images in Downloads", "listing map.png, photo.jpg"),
    ("list PDFs in Downloads including subfolders", r"listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf"),
    ("open notes.txt then move it to Archive", r"Open notes.txt | Move notes.txt -> Archive\notes.txt"),
])
def test_additional_phrases(model, tmp_path, query, expected):
    kind, result = run(model, tmp_path, query)
    assert kind in {"needs_approval", "executed"}
    assert result == expected


def test_filtered_move_rechecks_selection_before_approval(model, tmp_path):
    from backend.security.config import SecurityConfig
    from backend.security.paths import PathPolicy
    from backend.services.assistant import Assistant
    root = tmp_path / "Workspace"
    src, dst = root / "Downloads", root / "Archive"
    src.mkdir(parents=True)
    dst.mkdir()
    (src / "small.pdf").write_bytes(b"x")
    other = src / "large.pdf"
    other.write_bytes(b"x" * 2000)
    assistant = Assistant(model, PathPolicy(SecurityConfig((root,), (), root)),
                          tmp_path / "journal", tmp_path / "backup")
    query = "move PDFs smaller than 1 KB from Downloads to Archive"
    preview = assistant.handle(query)
    assert preview.kind == "needs_approval"
    assert "999 bytes" in preview.prepared.reads[0].selection
    assert len(preview.prepared.operations) == 1
    other.write_bytes(b"smaller")
    assert assistant.approve(preview.turn_id, preview.digest).kind == "error"
    assert not list(dst.iterdir())
    other.write_bytes(b"x" * 2000)
    preview = assistant.handle(query)
    assert assistant.approve(preview.turn_id, preview.digest).report.succeeded
    assert (dst / "small.pdf").exists() and other.exists()

