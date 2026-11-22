from __future__ import annotations

import codecs
import re
from dataclasses import dataclass

from .common import ToolError, require_abs

MAX_READ_BYTES = 64 * 1024
MAX_LINES = 200
MAX_CHARS = 8000

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class TextRead:
    text: str
    size: int            # size of the whole file in bytes
    lines_shown: int
    truncated: bool      # the file has more than what is shown
    encoding: str
    empty: bool


def read_text(path, *, max_bytes: int = MAX_READ_BYTES, max_lines: int = MAX_LINES,
              max_chars: int = MAX_CHARS) -> TextRead:
    """Read the start of a text file for display. Refuses binary files. Never reads more than
    max_bytes, so a huge file can't use up memory."""
    path = require_abs(path)
    if not path.is_file():
        raise ToolError(f"'{path.name}' isn't a file.")
    size = path.stat().st_size
    with open(path, "rb") as fh:
        chunk = fh.read(max_bytes)
    if not chunk:
        return TextRead("", size, 0, False, "UTF-8", True)
    more = size > len(chunk)

    utf16 = chunk.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    binary = ToolError(f"'{path.name}' looks like a binary file, so I won't show it as text.")
    if not utf16:
        if b"\x00" in chunk:
            raise binary
        odd = sum(1 for b in chunk if b < 9 or 13 < b < 32)       # control bytes other than \t \n \r
        if odd / len(chunk) > 0.02:
            raise binary

    try:                      # an incomplete character at the cut is held back, not an error
        if utf16:
            text = codecs.getincrementaldecoder("utf-16")().decode(chunk, final=not more)
            encoding = "UTF-16"
        else:
            text = codecs.getincrementaldecoder("utf-8-sig")().decode(chunk, final=not more)
            encoding = "UTF-8"
    except UnicodeDecodeError:
        if utf16:
            raise ToolError(f"'{path.name}' isn't valid UTF-16 text.") from None
        text = chunk.decode("cp1252", errors="replace")
        encoding = "Windows-1252"

    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    truncated = more
    if len(lines) > max_lines:
        lines, truncated = lines[:max_lines], True
    out = "\n".join(lines)
    if len(out) > max_chars:
        out, truncated = out[:max_chars], True
    shown = out.count("\n") + 1 if out else 0
    return TextRead(out, size, shown, truncated, encoding, False)