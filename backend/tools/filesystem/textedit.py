from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

from .common import ToolError, ToolResult, identity, require_abs, sha256_file

MAX_EDIT_BYTES = 1_000_000


def _silent_remove(path) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _to_lf(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n")


def read_for_edit(path: Path) -> bytes:
    """The file's bytes, after checking it is a file of a size we are willing to edit."""
    if not path.is_file():
        raise ToolError(f"'{path.name}' isn't a file.")
    if path.stat().st_size > MAX_EDIT_BYTES:
        raise ToolError(f"'{path.name}' is too large to edit safely.")
    return path.read_bytes()


def compute_edit(raw: bytes, name: str, operation: str, *, text: str | None = None,
                 old_text: str | None = None, new_text: str | None = None) -> tuple[bytes, int]:
    """Pure: what the file would contain after the edit. Returns (new bytes, replacements).
    Raises ToolError for anything that can't be edited without altering the rest of the file.
    The real edit and the preview both use this, so they can never disagree."""
    if b"\x00" in raw:
        raise ToolError(f"'{name}' doesn't look like a text file.")
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError(f"'{name}' isn't UTF-8 text, so I won't risk corrupting it.") from None
    crlf, lf = raw.count(b"\r\n"), raw.count(b"\n")
    if crlf and crlf != lf:
        raise ToolError(f"'{name}' mixes line-ending styles, so I won't edit it.")
    nl = "\r\n" if crlf else "\n"
    work = content.replace("\r\n", "\n")
    if "\r" in work:
        raise ToolError(f"'{name}' uses old-style line endings, so I won't edit it.")

    replacements = 0
    if operation == "append":
        if not text:
            raise ToolError("There is no text to add.")
        add = _to_lf(text)
        if work and not work.endswith("\n"):
            work += "\n"
        new_work = work + add + ("" if add.endswith("\n") else "\n")
    elif operation == "replace":
        if not old_text or new_text is None:
            raise ToolError("Replace needs the old text and the new text.")
        old, new = _to_lf(old_text), _to_lf(new_text)
        replacements = work.count(old)
        if replacements == 0:
            raise ToolError("I couldn't find that text in the file. Matching is exact, "
                            "including capital letters.")
        new_work = work.replace(old, new)
        if new_work == work:
            raise ToolError("That replacement wouldn't change anything.")
    else:
        raise ToolError(f"Unknown edit operation '{operation}'.")

    data = (new_work.replace("\n", "\r\n") if nl == "\r\n" else new_work).encode("utf-8")
    if len(data) > MAX_EDIT_BYTES:
        raise ToolError("The edited file would be too large.")
    return data, replacements


def preview_edit(path, operation: str, *, text: str | None = None, old_text: str | None = None,
                 new_text: str | None = None) -> list[str]:
    """Problems an edit would hit, found WITHOUT changing anything. Empty means it should work."""
    try:
        p = require_abs(path)
        raw = read_for_edit(p)
        compute_edit(raw, p.name, operation, text=text, old_text=old_text, new_text=new_text)
    except ToolError as exc:
        return [str(exc)]
    except OSError as exc:
        return [f"I can't read '{Path(str(path)).name}': {exc}"]
    try:                              # best effort: catches read-only files and many locks
        with open(p, "r+b"):
            pass
    except OSError:
        return [f"'{p.name}' is read-only or in use by another program, so I can't edit it."]
    return []


def count_replacements(path, old_text: str) -> int | None:
    """How many places a replace would change, or None if that can't be told."""
    try:
        raw = read_for_edit(require_abs(path))
        content = raw.decode("utf-8").replace("\r\n", "\n")
        return content.count(_to_lf(old_text))
    except (ToolError, OSError, UnicodeDecodeError):
        return None


def edit_text(path, operation: str, *, text: str | None = None, old_text: str | None = None,
              new_text: str | None = None, backup_dir=None, expected_hash=None) -> ToolResult:
    """Append a line, or replace every exact occurrence of a text. Refuses anything it
    can't edit without altering the rest of the file."""
    path = require_abs(path)
    raw = read_for_edit(path)
    before_id = identity(path)
    before = hashlib.sha256(raw).hexdigest()
    if expected_hash and expected_hash != before:
        raise ToolError("The file changed after approval. Review the edit again.")
    data, replacements = compute_edit(raw, path.name, operation, text=text,
                                      old_text=old_text, new_text=new_text)

    backup_path = None
    if backup_dir is not None:
        bdir = Path(backup_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        backup_path = bdir / f"{before[:16]}-{path.name}.bak"
        if not backup_path.exists():
            from backend.atomic import staged_file
            with staged_file(backup_path) as staging:
                staging.write_bytes(raw)
                if sha256_file(staging) != before:
                    raise ToolError("Backup verification failed.")
        if hashlib.sha256(backup_path.read_bytes()).hexdigest() != before:
            raise ToolError("The backup didn't match the original, so I stopped.")

    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if identity(path) != before_id or sha256_file(path) != before:
            raise ToolError("The file changed while I was editing it. Nothing was changed.")
        os.replace(tmp, path)
    except ToolError:
        _silent_remove(tmp)
        raise
    except OSError as exc:
        _silent_remove(tmp)
        raise ToolError(f"Couldn't save the edit: {exc}") from exc

    if path.read_bytes() != data:
        raise ToolError("The saved file doesn't match the intended content.",
                        partial={"path": str(path),
                                 "backup": str(backup_path) if backup_path else None})
    after = hashlib.sha256(data).hexdigest()
    undo = None
    if backup_path:
        undo = {"op": "restore_backup", "path": str(path), "backup": str(backup_path),
                "expected_sha256": after, "backup_sha256": before,
                "original_identity": before_id, "identity": identity(path)}
    return ToolResult("edit_text_file", f"Edited {path}",
                      {"path": str(path), "operation": operation, "replacements": replacements,
                       "before_sha256": before, "after_sha256": after,
                       "backup": str(backup_path) if backup_path else None},
                      undo=undo)
