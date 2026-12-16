import json
import os
import shutil
import sys
import uuid
from pathlib import Path

import pytest

from backend import appdirs, launcher
from backend.nlp.confidence import Confidence
from backend.security.config import SecurityConfig, build_config, load_config
from backend.security.errors import SecurityError
from backend.security.paths import PathPolicy
from backend.selfcheck import run_self_check
from backend.services.assistant import Assistant


def fixed(_root):
    return True


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    """Pretend to be the packaged exe."""
    app = tmp_path / "app"
    app.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(app / "_internal"), raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "SmartManager.exe"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("SMART_MANAGER_HOME", raising=False)
    return tmp_path


# ------------------------------------------------------------------- folders
def test_development_paths(monkeypatch):
    monkeypatch.delenv("SMART_MANAGER_HOME", raising=False)
    root = Path(appdirs.__file__).resolve().parents[1]
    assert not appdirs.is_frozen()
    assert appdirs.resource_dir() == root and appdirs.install_dir() == root
    assert appdirs.data_dir() == root / "data"


def test_packaged_paths(frozen):
    assert appdirs.is_frozen()
    assert appdirs.data_dir() == frozen / "local" / "SmartManager"
    assert appdirs.install_dir() == frozen / "app"
    assert appdirs.resource_dir() == frozen / "app" / "_internal"


def test_the_data_folder_can_be_overridden_but_only_with_a_full_path(tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_MANAGER_HOME", str(tmp_path / "mine"))
    assert appdirs.data_dir() == tmp_path / "mine"
    monkeypatch.setenv("SMART_MANAGER_HOME", "relative")
    with pytest.raises(ValueError):
        appdirs.data_dir()


def test_the_apps_own_folders_are_protected(frozen):
    paths = appdirs.protected_app_paths()
    assert frozen / "app" in paths and frozen / "local" / "SmartManager" in paths


def test_a_shared_folder_is_listed_once(frozen, monkeypatch):
    monkeypatch.setenv("SMART_MANAGER_HOME", str(frozen / "app"))
    assert appdirs.protected_app_paths() == [frozen / "app"]


# ------------------------------------------------------------ security config
def test_the_data_and_install_folders_are_protected_in_real_use(tmp_path, monkeypatch):
    data = tmp_path / "appdata"
    monkeypatch.setenv("SMART_MANAGER_HOME", str(data))
    cfg = build_config(home=tmp_path / "home", folders=[tmp_path / "Mine"],
                       include_default_folders=False, is_fixed_drive=fixed)
    assert data in cfg.protected_paths
    with pytest.raises(SecurityError, match="protected"):
        build_config(home=tmp_path / "home", folders=[data / "x"],
                     include_default_folders=False, is_fixed_drive=fixed)


def test_an_explicit_project_root_is_used_exactly_as_given(tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_MANAGER_HOME", str(tmp_path / "appdata"))
    cfg = build_config(home=tmp_path / "home", project_root=tmp_path / "proj",
                       folders=[tmp_path / "Mine"], include_default_folders=False,
                       is_fixed_drive=fixed)
    assert tmp_path / "proj" in cfg.protected_paths
    assert tmp_path / "appdata" not in cfg.protected_paths


def test_the_config_file_lives_in_the_data_folder(tmp_path, monkeypatch):
    data = tmp_path / "appdata"
    data.mkdir()
    (data / "security.json").write_text(json.dumps(
        {"include_default_folders": False, "allowed_roots": [str(tmp_path / "Mine")]}))
    monkeypatch.setenv("SMART_MANAGER_HOME", str(data))
    assert load_config(home=tmp_path / "home").allowed_roots == (tmp_path / "Mine",)


# ------------------------------------------------------------------ launcher
@pytest.fixture
def quiet(monkeypatch):
    shown = []
    monkeypatch.setattr(launcher, "show_message", lambda title, text: shown.append(text))
    monkeypatch.setattr(launcher, "acquire_single_instance", lambda *a, **k: True)
    monkeypatch.setattr(sys, "argv", ["prog"])
    return shown


def log_text(root) -> str:
    return (root / "local" / "SmartManager" / "smartmanager.log").read_text(encoding="utf-8")


def test_real_folders_are_allowed_only_when_packaged(quiet, tmp_path, monkeypatch):
    seen = []

    def fake():
        seen.append(sys.argv[1:])
        return 0

    assert launcher.run(fake, argv=[]) == 0 and seen[-1] == []            # development
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("SMART_MANAGER_HOME", str(tmp_path / "d"))
    launcher.run(fake, argv=[])
    assert seen[-1] == ["--allow-real-folders"]
    launcher.run(fake, argv=["--sandbox", "X"])
    assert seen[-1] == ["--sandbox", "X"]
    launcher.run(fake, argv=["--sandbox=X"])
    assert seen[-1] == ["--sandbox=X"]
    assert sys.argv == ["prog"]                                           # restored


def test_a_failed_start_is_explained_and_logged(quiet, frozen):
    def fake():
        print("The model isn't trained yet.")
        return 1

    assert launcher.run(fake, argv=[]) == 1
    assert "model isn't trained" in quiet[0]
    assert "model isn't trained" in log_text(frozen)


def test_a_crash_is_logged_and_explained(quiet, frozen):
    def fake():
        raise RuntimeError("kaboom")

    assert launcher.run(fake, argv=[]) == 1
    assert "kaboom" in quiet[0] and "WebView2" in quiet[0]
    assert "Traceback" in log_text(frozen)


def test_a_second_copy_is_refused_politely(quiet, frozen, monkeypatch):
    monkeypatch.setattr(launcher, "acquire_single_instance", lambda *a, **k: False)
    ran = []
    assert launcher.run(lambda: ran.append(1) or 0, argv=[]) == 0
    assert ran == [] and "already running" in quiet[0]


def test_no_dialogs_while_self_checking(quiet, frozen, monkeypatch):
    monkeypatch.setattr("backend.selfcheck.main", lambda: 1)
    assert launcher.run(lambda: 0, argv=["--self-check", "--sandbox", "X"]) == 1
    assert quiet == []


def test_a_windowed_app_with_no_console_still_works(quiet, frozen, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    def fake():
        print("hello from the app")
        sys.stderr.write("warning text\n")
        assert sys.stderr.isatty() is False
        return 0

    assert launcher.run(fake, argv=[]) == 0
    text = log_text(frozen)
    assert "hello from the app" in text and "warning text" in text
    assert sys.stdout is None and sys.stderr is None


def test_tee_keeps_recent_text():
    out = []

    class Sink:
        def write(self, t):
            out.append(t)

        def flush(self):
            pass

    tee = launcher.Tee(Sink(), None)
    tee.write("abc")
    assert out == ["abc"] and tee.text() == "abc" and tee.isatty() is False
    tee.write("x" * 5000)
    assert len(tee.text()) <= 4000


@pytest.mark.skipif(os.name != "nt", reason="named mutexes are a Windows feature")
def test_only_one_instance_may_run():
    name = f"Local\\SmartManagerTest.{uuid.uuid4().hex}"
    assert launcher.acquire_single_instance(name) is True
    assert launcher.acquire_single_instance(name) is False


# ----------------------------------------------------------------- self-check
class StubClassifier:
    def predict(self, text):
        intent = "LIST" if text.startswith("list") else "UNSUPPORTED"
        return Confidence(intent, 0.95, "UNSUPPORTED", 0.9)


class Setup:
    pass


@pytest.fixture
def sc(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    s = Setup()
    s.root, s.sandbox, s.bin = base, base / "Sandbox", base / "bin"
    s.sandbox.mkdir()
    s.bin.mkdir()
    (s.sandbox / "a.txt").write_text("x")
    ui = base / "res" / "frontend" / "dist"
    ui.mkdir(parents=True)
    (ui / "index.html").write_text("<html></html>")
    monkeypatch.setenv("SMART_MANAGER_HOME", str(base / "data"))
    monkeypatch.setattr("backend.selfcheck.resource_dir", lambda: base / "res")
    cfg = SecurityConfig(allowed_roots=(s.sandbox,), protected_paths=(), default_scope=s.sandbox)

    def build(path, allow_real):
        return Assistant(StubClassifier(), PathPolicy(cfg), journal_dir=base / "journal",
                         backup_dir=base / "bak"), cfg

    s.build = build
    s.trash = lambda p: shutil.move(p, str(s.bin / Path(p).name))
    return s


def check_all(sc, **over):
    args = dict(build=sc.build, load_model=lambda: StubClassifier(), trash=sc.trash)
    args.update(over)
    return run_self_check(sc.sandbox, **args)


def test_a_healthy_setup_passes(sc, capsys):
    assert check_all(sc) == 0
    out = capsys.readouterr().out
    assert "SELF-CHECK PASSED" in out and "FAIL" not in out
    assert len(list(sc.bin.iterdir())) == 1          # the throw-away file went to the (fake) bin


def test_a_missing_model_is_reported(sc, capsys):
    def no_model():
        raise RuntimeError("no model file")

    assert check_all(sc, load_model=no_model) == 1
    out = capsys.readouterr().out
    assert "FAIL intent model" in out and "SELF-CHECK FAILED" in out


def test_a_missing_interface_is_reported(sc, capsys, monkeypatch):
    monkeypatch.setattr("backend.selfcheck.resource_dir", lambda: sc.root / "nothing")
    assert check_all(sc) == 1
    assert "FAIL user interface files" in capsys.readouterr().out


def test_a_failed_setup_is_reported_not_raised(sc, capsys):
    def broken(path, allow_real):
        raise SecurityError("nope")

    assert check_all(sc, build=broken) == 1
    out = capsys.readouterr().out
    assert "FAIL assistant and security" in out and "FAIL answering a request" in out
    assert "FAIL local server" in out


def test_a_broken_recycle_bin_is_reported(sc, capsys):
    assert check_all(sc, trash=lambda p: None) == 1          # "succeeds" but the file is still there
    assert "FAIL recycle bin" in capsys.readouterr().out