from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "SmartManager"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def resource_dir() -> Path:
    """Where read-only files shipped with the app live (the trained model, the built UI)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", None) or Path(sys.executable).parent)
    return _project_root()


def install_dir() -> Path:
    return Path(sys.executable).parent if is_frozen() else _project_root()


def data_dir() -> Path:
    """Where the app keeps its own files: history database, safety journal, backups,
    security.json. SMART_MANAGER_HOME overrides it (used by tests and the smoke test)."""
    override = os.environ.get("SMART_MANAGER_HOME")
    if override:
        path = Path(override)
        if not path.is_absolute():
            raise ValueError("SMART_MANAGER_HOME must be a full path.")
        return path
    if is_frozen():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_NAME
    return _project_root() / "data"


def protected_app_paths() -> list[Path]:
    """The app's own folders. The security layer never lets a request touch them."""
    out: list[Path] = []
    seen: set[str] = set()
    for p in (install_dir(), data_dir()):
        key = os.path.normcase(os.path.abspath(p))
        if key not in seen:
            seen.add(key)
            out.append(Path(p))
    return out