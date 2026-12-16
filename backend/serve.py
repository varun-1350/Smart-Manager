from __future__ import annotations

import argparse
import secrets
import sqlite3
from pathlib import Path

import uvicorn

from backend.api.app import create_app
from backend.appdirs import data_dir
from backend.maintenance import auto_cleanup
from backend.nlp.intent_classifier import IntentClassifier, ModelNotTrainedError
from backend.resolution.memory import FolderMemory, WorkspaceStore
from backend.resolution.resolver import FolderResolver
from backend.security.config import load_config, sandbox_config
from backend.security.errors import SecurityError
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.storage.db import Database
from backend.storage.feedback import FeedbackStore
from backend.storage.history import HistoryStore
from backend.storage.settings import SettingsStore

PROJECT = Path(__file__).resolve().parents[1]


class StartupError(Exception):
    """Something needed at startup couldn't be set up. The message is safe to print."""


def build_assistant(sandbox, allow_real_folders, *, defer_cleanup=False):
    """Raises SecurityError or ModelNotTrainedError with a message that is safe to print."""
    if not sandbox and not allow_real_folders:
        raise SecurityError("Refusing to start on your real folders. "
                            "Use --sandbox FOLDER, or add --allow-real-folders.")
    classifier = IntentClassifier.load()
    cfg = sandbox_config(sandbox) if sandbox else load_config()
    try:
        db = Database(data_dir() / "smartmanager.db")
    except (sqlite3.Error, OSError) as exc:
        raise StartupError(f"Couldn't open the history database: {exc}") from exc
    if db.quarantined:
        print(f"The old history file was damaged, so I set it aside as "
              f"{db.quarantined.name} and started a new one.")
    settings = SettingsStore(db)
    history = HistoryStore(db, settings)
    policy = PathPolicy(cfg)
    resolver = FolderResolver(policy, FolderMemory(db, settings), WorkspaceStore(db))
    assistant = Assistant(classifier, policy,
                          journal_dir=data_dir() / "journal",
                          backup_dir=data_dir() / "backups", history=history,
                          resolver=resolver)
    assistant.feedback = FeedbackStore(db)
    if defer_cleanup:
        assistant.startup_cleanup = lambda: auto_cleanup(settings, assistant.journal_dir, assistant.backup_dir)
        return assistant, cfg
    tidy = auto_cleanup(settings, assistant.journal_dir, assistant.backup_dir)
    if tidy and tidy.deleted:
        print(f"Tidied {tidy.deleted} old safety file(s), freeing {tidy.freed_bytes // 1024} KB.")
    return assistant, cfg


def main() -> int:
    ap = argparse.ArgumentParser(description="Smart Manager local API")
    ap.add_argument("--sandbox", help="Allow ONLY this folder (recommended for testing).")
    ap.add_argument("--allow-real-folders", action="store_true",
                    help="Required to run on your real folders when no sandbox is given.")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    try:
        assistant, cfg = build_assistant(args.sandbox, args.allow_real_folders)
    except (ModelNotTrainedError, SecurityError, StartupError) as exc:
        print(exc)
        return 1

    token = secrets.token_urlsafe(32)               # new every launch
    app = create_app(assistant, token)
    print("Allowed folders:\n  " + "\n  ".join(str(p) for p in cfg.allowed_roots))
    print(f"\nListening on http://127.0.0.1:{args.port}  (this machine only)")
    print(f"Session token (development only): {token}")
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")   # host is fixed
    return 0


if __name__ == "__main__":
    raise SystemExit(main())