"""Zips the packaged app, safely.

    python scripts\\make_zip.py dist\\SmartManager dist\\SmartManager-0.8.2.zip

Writes to a temporary file, waits for files another program still has open (antivirus often
scans a fresh exe), checks the finished zip against the folder, and only then puts it in
place. It never leaves a half-written zip behind and never reports success after a failure.
"""
from __future__ import annotations

import hashlib
import os
import sys
import time
import zipfile
from pathlib import Path
from typing import Callable


class ZipBuildError(Exception):
    pass


def _can_read(path: Path) -> bool:
    try:
        with open(path, "rb"):
            return True
    except OSError:
        return False


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify(part: Path, expected: dict[str, int]) -> None:
    with zipfile.ZipFile(part) as zf:
        bad = zf.testzip()
        if bad:
            raise ZipBuildError(f"The zip failed its own check at {bad}.")
        actual = {i.filename: i.file_size for i in zf.infolist()}
    if actual != expected:
        raise ZipBuildError("The zip doesn't match the folder it was made from.")


def build_zip(folder, zip_path, *, retries: int = 8, delay: float = 3.0,
              can_read: Callable[[Path], bool] = _can_read,
              sleep: Callable[[float], None] = time.sleep) -> str:
    """Returns the zip's SHA-256. Raises ZipBuildError (or OSError) on any problem."""
    folder, zip_path = Path(folder).resolve(), Path(zip_path)
    if not folder.is_dir():
        raise ZipBuildError(f"{folder} isn't a folder.")
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    if not files:
        raise ZipBuildError(f"{folder} has no files.")
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    part = zip_path.with_name(zip_path.name + ".part")
    if part.exists():
        part.unlink()
    expected: dict[str, int] = {}
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for path in files:
                for _ in range(retries):
                    if can_read(path):
                        break
                    sleep(delay)
                else:
                    raise ZipBuildError(f"{path} is still in use by another program. "
                                        "Close it (or wait for the antivirus scan) and try again.")
                arc = f"{folder.name}/{path.relative_to(folder).as_posix()}"
                try:
                    zf.write(path, arc)
                except OSError as exc:
                    raise ZipBuildError(f"Couldn't add {path}: {exc}") from exc
                expected[arc] = path.stat().st_size
        _verify(part, expected)
        os.replace(part, zip_path)          # the old zip is only replaced by a verified new one
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    return _sha256(zip_path)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python scripts\\make_zip.py <folder> <zip file>")
        return 1
    try:
        digest = build_zip(argv[1], argv[2])
    except (ZipBuildError, OSError) as exc:
        print(f"ZIP FAILED: {exc}")
        return 1
    out = Path(argv[2])
    Path(str(out) + ".sha256").write_text(f"{digest}  {out.name}\n", encoding="utf-8")
    print(f"{out.name}  {out.stat().st_size / 1e6:.1f} MB")
    print(f"SHA-256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))