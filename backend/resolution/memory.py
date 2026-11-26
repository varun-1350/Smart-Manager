from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from backend.storage.db import Database
from backend.storage.settings import SettingsStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class FolderMemory:
    """Which folder you picked for a name. A convenience only: every failure is swallowed
    (or reported as a message), and every remembered path is re-validated before use."""

    MAX_ROWS = 200

    def __init__(self, db: Database, settings: SettingsStore):
        self.db, self.settings = db, settings

    def enabled(self) -> bool:
        return self.settings.get("remember_folders")

    def lookup(self, key: str) -> str | None:
        try:
            if not self.enabled():
                return None
            with self.db.connection() as conn:
                row = conn.execute("SELECT path FROM folder_memory WHERE name_key = ?",
                                   (key,)).fetchone()
            return row["path"] if row else None
        except sqlite3.Error:
            return None

    def remember(self, key: str, path: str) -> str | None:
        """Returns None on success (or when memory is off), else a message."""
        try:
            if not self.enabled():
                return None
            with self.db.connection() as conn:
                conn.execute(
                    "INSERT INTO folder_memory(name_key, path, uses, last_used) VALUES (?, ?, 1, ?) "
                    "ON CONFLICT(name_key) DO UPDATE SET path = excluded.path, "
                    "uses = uses + 1, last_used = excluded.last_used", (key, path, _now()))
                conn.execute(
                    "DELETE FROM folder_memory WHERE name_key NOT IN (SELECT name_key FROM "
                    "folder_memory ORDER BY last_used DESC, rowid DESC LIMIT ?)", (self.MAX_ROWS,))
        except sqlite3.Error as exc:
            return f"I couldn't remember that folder ({exc})."
        return None

    def touch(self, key: str) -> None:
        try:
            with self.db.connection() as conn:
                conn.execute("UPDATE folder_memory SET uses = uses + 1, last_used = ? "
                             "WHERE name_key = ?", (_now(), key))
        except sqlite3.Error:
            pass

    def forget(self, key: str) -> None:
        try:
            with self.db.connection() as conn:
                conn.execute("DELETE FROM folder_memory WHERE name_key = ?", (key,))
        except sqlite3.Error:
            pass

    def clear(self) -> int:
        with self.db.connection() as conn:
            deleted = conn.execute("DELETE FROM folder_memory").rowcount
        try:
            with self.db.connection() as conn:
                conn.execute("VACUUM")
        except sqlite3.Error:
            pass
        return deleted


class WorkspaceStore:
    """The one folder the user works in. Searched before everything else."""
    KEY = "workspace"

    def __init__(self, db: Database):
        self.db = db

    def get(self) -> str | None:
        try:
            with self.db.connection() as conn:
                row = conn.execute("SELECT value FROM app_state WHERE key = ?",
                                   (self.KEY,)).fetchone()
            return row["value"] if row else None
        except sqlite3.Error:
            return None

    def set(self, path: str) -> None:
        with self.db.connection() as conn:
            conn.execute("INSERT OR REPLACE INTO app_state(key, value) VALUES (?, ?)",
                         (self.KEY, path))

    def clear(self) -> None:
        with self.db.connection() as conn:
            conn.execute("DELETE FROM app_state WHERE key = ?", (self.KEY,))