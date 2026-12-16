"""Turns the corrections you saved in the app into training data.

    python -m backend.nlp.training.merge_feedback --dry-run     # show what would happen
    python -m backend.nlp.training.merge_feedback               # do it
    python -m backend.nlp.training.merge_feedback --db "C:\\Users\\you\\AppData\\Local\\SmartManager\\smartmanager.db"

Then:  generate_data, train, evaluate  (the 'WRONG FILE CHANGE APPROVED' line must stay 0), pytest.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
from pathlib import Path

from backend.appdirs import data_dir
from backend.nlp.intents import LABELS, SAME_ACTION

from .generate_data import _key
from .train import load_training_data

MANUAL_PATH = Path(__file__).parent / "manual_intents.json"


def merge_rows(rows, manual: dict, known: dict):
    """rows: [(id, text, intent)]. `manual` ({label: [texts]}) and `known` ({key: label}) are
    updated in place. Returns (added, duplicates, conflicts, invalid, done_ids). A correction that
    contradicts existing training text is reported and NOT merged: you decide."""
    added: dict[str, int] = {}
    duplicates = 0
    conflicts: list[str] = []
    invalid: list[str] = []
    done: list[int] = []
    for rid, text, intent in rows:
        if intent not in LABELS:
            invalid.append(f"'{text}' has an unknown label '{intent}'")
            continue
        key = _key(text)
        have = known.get(key)
        if have is None:
            manual.setdefault(intent, []).append(text)
            known[key] = intent
            added[intent] = added.get(intent, 0) + 1
            done.append(rid)
        elif have == intent or frozenset({have, intent}) in SAME_ACTION:
            duplicates += 1
            done.append(rid)
        else:
            conflicts.append(f"'{text}': you said {intent}, but similar training text says {have}")
    return added, duplicates, conflicts, invalid, done


def _write_manual(path: Path, manual: dict) -> None:
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))      # keep the previous version
    from backend.atomic import staged_file
    with staged_file(path) as tmp:
        tmp.write_text(json.dumps(manual, indent=2, ensure_ascii=False), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Merge saved corrections into training data")
    ap.add_argument("--db", help="the app database (default: this computer's app data)")
    ap.add_argument("--manual", default=str(MANUAL_PATH), help="manual_intents.json to update")
    ap.add_argument("--dry-run", action="store_true", help="show what would happen, change nothing")
    args = ap.parse_args(argv)

    db_path = Path(args.db) if args.db else data_dir() / "smartmanager.db"
    if not db_path.is_file():
        print(f"No database at {db_path}. Pass --db with the path to smartmanager.db.")
        return 1
    manual_path = Path(args.manual)
    manual: dict = {}
    if manual_path.exists():
        try:
            manual = json.loads(manual_path.read_text(encoding="utf-8-sig"))
            if not isinstance(manual, dict):
                raise ValueError("it must be a JSON object")
        except (OSError, ValueError) as exc:
            print(f"Couldn't read {manual_path}: {exc}")
            return 1

    conn = sqlite3.connect(db_path)
    try:
        try:
            rows = [(r[0], r[1], r[2]) for r in conn.execute(
                "SELECT id, text, intent FROM feedback WHERE merged = 0 ORDER BY id")]
        except sqlite3.OperationalError:
            print("No corrections have been saved yet.")
            return 0
        if not rows:
            print("No new corrections.")
            return 0

        known: dict[str, str] = {}
        try:
            texts, labels = load_training_data()
            known.update({_key(t): label for t, label in zip(texts, labels)})
        except (OSError, ValueError):
            pass                                  # intents.json not generated yet: manual only
        for label, texts_ in manual.items():
            for t in texts_:
                known.setdefault(_key(t), label)

        added, dupes, conflicts, invalid, done = merge_rows(rows, manual, known)
        print(f"{len(rows)} saved correction(s): {sum(added.values())} new, {dupes} already known, "
              f"{len(conflicts)} conflicting, {len(invalid)} invalid.")
        for label, n in sorted(added.items()):
            print(f"  + {n} for {label}")
        for line in (*conflicts, *invalid):
            print(f"  ! {line}")
        if conflicts:
            print("Conflicting ones were left alone. Fix them in manual_intents.json by hand "
                  "if you're sure.")
        if args.dry_run:
            print("Dry run: nothing was changed.")
            return 0
        if added:
            _write_manual(manual_path, manual)
        if done:
            conn.executemany("UPDATE feedback SET merged = 1 WHERE id = ?", [(i,) for i in done])
            conn.commit()
        print("Next:\n  python -m backend.nlp.training.generate_data\n"
              "  python -m backend.nlp.training.train\n"
              "  python -m backend.nlp.training.evaluate   (WRONG FILE CHANGE APPROVED must be 0)\n"
              "  python -m pytest backend\\tests -q")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())