from __future__ import annotations

import ctypes
import os
import sys
import traceback
from pathlib import Path

from backend.appdirs import data_dir, is_frozen

MUTEX_NAME = "Local\\SmartManager.SingleInstance"
LOG_NAME = "smartmanager.log"
MAX_LOG_BYTES = 1_000_000
ERROR_ALREADY_EXISTS = 183
_held: list = []                    # keeps mutex handles alive for the life of the process


def acquire_single_instance(name: str = MUTEX_NAME) -> bool:
    """True if this is the only running copy. Two copies would share one database."""
    if os.name != "nt":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    handle = kernel32.CreateMutexW(None, 0, name)
    if not handle:
        return True                 # couldn't ask: don't lock the user out
    _held.append(handle)
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def show_message(title: str, text: str) -> None:
    if os.name != "nt":
        print(f"{title}: {text}", file=sys.stderr)
        return
    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)     # error icon
    except Exception:
        pass


class Tee:
    """Writes to several streams and keeps the recent text, so a failed start can be explained."""
    encoding = "utf-8"

    def __init__(self, *streams):
        self._streams = [s for s in streams if s is not None]
        self._recent = ""

    def write(self, text) -> int:
        text = str(text)
        self._recent = (self._recent + text)[-4000:]
        for stream in self._streams:
            try:
                stream.write(text)
            except Exception:
                pass
        return len(text)

    def flush(self) -> None:
        for stream in self._streams:
            try:
                stream.flush()
            except Exception:
                pass

    def isatty(self) -> bool:       # uvicorn asks this when choosing log colours
        return False

    def text(self) -> str:
        return self._recent


def _open_log():
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / LOG_NAME
    try:
        if path.exists() and path.stat().st_size > MAX_LOG_BYTES:
            os.replace(path, path.with_suffix(".old"))
    except OSError:
        pass
    return path, open(path, "a", encoding="utf-8", buffering=1)


def _has_folder_choice(argv: list[str]) -> bool:
    return any(a in ("--sandbox", "--allow-real-folders") or a.startswith("--sandbox=")
               for a in argv)


def _crash_text(detail: str, log_path) -> str:
    lines = detail.strip().splitlines()
    last = lines[-1] if lines else "Unknown error"
    where = f"\n\nDetails are in:\n{log_path}" if log_path else ""
    return (f"Smart Manager hit a problem and had to stop.\n\n{last}{where}\n\n"
            "If the window never appeared, install the free Microsoft Edge WebView2 Runtime "
            "and try again.")


def run(main, argv=None) -> int:
    """Run the app the way the packaged exe needs: log to a file (a windowed exe has no
    console), explain failures in a dialog, allow only one copy, and start on the real folders
    (a deliberate choice: installing the exe is the consent). Development does not use this."""
    argv = list(sys.argv[1:] if argv is None else argv)
    self_check = "--self-check" in argv
    frozen = is_frozen()
    interactive = frozen and not self_check
    saved = (sys.argv, sys.stdout, sys.stderr)
    log_path, log_file, tee = None, None, None
    opened: list = []
    if frozen:
        try:
            log_path, log_file = _open_log()
            tee = Tee(saved[1], log_file)
            sys.stdout = tee
            sys.stderr = Tee(saved[2], log_file)
        except OSError:
            pass
    for name in ("stdout", "stderr"):                 # a windowed exe starts with these as None
        if getattr(sys, name) is None:
            stream = open(os.devnull, "w", encoding="utf-8")
            opened.append(stream)
            setattr(sys, name, stream)
    try:
        if not self_check and not acquire_single_instance():
            if interactive:
                show_message("Smart Manager", "Smart Manager is already running.")
            return 0
        if frozen and not _has_folder_choice(argv):
            argv.append("--allow-real-folders")
        if self_check:
            from backend.selfcheck import main as target
        else:
            target = main
        sys.argv = [saved[0][0] if saved[0] else "SmartManager", *argv]
        code = target()
        code = 0 if code is None else code
        if code != 0 and interactive:
            text = (tee.text().strip() if tee else "") or "Smart Manager couldn't start."
            show_message("Smart Manager", text[-1500:])
        return code
    except Exception:
        detail = traceback.format_exc()
        print(detail, file=sys.stderr)
        if interactive:
            show_message("Smart Manager", _crash_text(detail, log_path))
        return 1
    finally:
        sys.argv, sys.stdout, sys.stderr = saved
        for stream in (*opened, log_file):
            try:
                if stream:
                    stream.close()
            except Exception:
                pass