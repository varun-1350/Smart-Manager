import hashlib
import importlib.util
import zipfile
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "make_zip", Path(__file__).resolve().parents[2] / "scripts" / "make_zip.py")
make_zip = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(make_zip)


@pytest.fixture
def app(tmp_path):
    root = tmp_path / "SmartManager"
    (root / "_internal" / "lib").mkdir(parents=True)
    (root / "SmartManager.exe").write_bytes(b"exe" * 1000)
    (root / "_internal" / "lib" / "a.dll").write_bytes(b"dll")
    (root / "_internal" / "data.txt").write_text("hello")
    return root


def part_of(out: Path) -> Path:
    return out.with_name(out.name + ".part")


def test_the_zip_holds_every_file_under_the_app_folder_name(app, tmp_path):
    out = tmp_path / "out" / "SmartManager-1.zip"
    digest = make_zip.build_zip(app, out, sleep=lambda s: None)
    with zipfile.ZipFile(out) as zf:
        assert sorted(zf.namelist()) == ["SmartManager/SmartManager.exe",
                                         "SmartManager/_internal/data.txt",
                                         "SmartManager/_internal/lib/a.dll"]
        assert zf.read("SmartManager/_internal/data.txt") == b"hello"
    assert digest == hashlib.sha256(out.read_bytes()).hexdigest()
    assert not part_of(out).exists()


def test_a_good_build_replaces_an_old_zip(app, tmp_path):
    out = tmp_path / "o.zip"
    out.write_bytes(b"old")
    make_zip.build_zip(app, out, sleep=lambda s: None)
    assert zipfile.is_zipfile(out)


def test_a_busy_file_is_waited_for(app, tmp_path):
    seen = {"n": 0}

    def can_read(p):
        if p.name == "SmartManager.exe":
            seen["n"] += 1
            return seen["n"] > 2
        return True

    sleeps = []
    out = tmp_path / "o.zip"
    make_zip.build_zip(app, out, can_read=can_read, sleep=sleeps.append, delay=3.0)
    assert sleeps == [3.0, 3.0] and zipfile.is_zipfile(out)


def test_a_file_that_stays_busy_fails_and_keeps_the_old_zip(app, tmp_path):
    out = tmp_path / "o.zip"
    out.write_bytes(b"old zip")
    with pytest.raises(make_zip.ZipBuildError, match="in use"):
        make_zip.build_zip(app, out, retries=3, can_read=lambda p: False, sleep=lambda s: None)
    assert out.read_bytes() == b"old zip" and not part_of(out).exists()


def test_a_failed_check_never_replaces_the_old_zip(app, tmp_path, monkeypatch):
    def bad(part, expected):
        raise make_zip.ZipBuildError("doesn't match")

    monkeypatch.setattr(make_zip, "_verify", bad)
    out = tmp_path / "o.zip"
    out.write_bytes(b"old zip")
    with pytest.raises(make_zip.ZipBuildError):
        make_zip.build_zip(app, out, sleep=lambda s: None)
    assert out.read_bytes() == b"old zip" and not part_of(out).exists()


def test_bad_folders_are_refused(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    for bad in (tmp_path / "nothing", empty):
        with pytest.raises(make_zip.ZipBuildError):
            make_zip.build_zip(bad, tmp_path / "o.zip")


def test_main_writes_the_checksum_file_and_reports_failures(app, tmp_path):
    out = tmp_path / "S.zip"
    assert make_zip.main(["make_zip.py", str(app), str(out)]) == 0
    line = Path(str(out) + ".sha256").read_text().strip()
    assert line == f"{hashlib.sha256(out.read_bytes()).hexdigest()}  S.zip"
    assert make_zip.main(["make_zip.py"]) == 1
    assert make_zip.main(["make_zip.py", str(tmp_path / "missing"), str(tmp_path / "x.zip")]) == 1