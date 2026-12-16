from __future__ import annotations

from datetime import datetime, timezone

from backend.nlp.intents import LABELS

from .db import Database


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class FeedbackStore:
    """Sentences the user marked 'Not what I meant', with what they meant. Local only.
    It changes nothing at runtime: the corrections only matter after retraining."""

    MAX_TEXT = 1000
    MAX_ROWS = 2000

    def __init__(self, db: Database):
        self.db = db

    def add(self, text, intent) -> int:
        """Returns the row id. Raises ValueError (with a message safe to show) on bad input."""
        if not isinstance(text, str):
            raise ValueError("The sentence must be text.")
        clean = text.replace("\x00", "").strip()
        if not clean:
            raise ValueError("The sentence is empty.")
        if len(clean) > self.MAX_TEXT:
            raise ValueError("The sentence is too long.")
        if intent not in LABELS:
            raise ValueError("That isn't one of the choices.")
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT id FROM feedback WHERE merged = 0 AND intent = ? AND lower(text) = lower(?)",
                (intent, clean)).fetchone()
            if row:                                   # the same correction twice is one correction
                return row["id"]
            new_id = conn.execute(
                "INSERT INTO feedback(created_at, text, intent) VALUES (?, ?, ?)",
                (_now(), clean, intent)).lastrowid
            conn.execute("DELETE FROM feedback WHERE id <= "
                         "(SELECT id FROM feedback ORDER BY id DESC LIMIT 1 OFFSET ?)",
                         (self.MAX_ROWS,))
        return new_id

    def pending(self) -> list[dict]:
        with self.db.connection() as conn:
            rows = conn.execute("SELECT id, created_at, text, intent FROM feedback "
                                "WHERE merged = 0 ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def count_pending(self) -> int:
        with self.db.connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM feedback WHERE merged = 0").fetchone()[0]

    def mark_merged(self, ids) -> None:
        with self.db.connection() as conn:
            conn.executemany("UPDATE feedback SET merged = 1 WHERE id = ?", [(i,) for i in ids])

    def clear(self) -> int:
        with self.db.connection() as conn:
            deleted = conn.execute("DELETE FROM feedback").rowcount
        try:
            with self.db.connection() as conn:
                conn.execute("VACUUM")
        except Exception:
            pass
        return deleted