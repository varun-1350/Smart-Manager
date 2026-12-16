"""Bounded ZIP operations. Never use archive names as unchecked filesystem paths."""
import hashlib
import os
import stat
import struct
import tempfile
import zipfile
import zlib
from dataclasses import replace
from pathlib import Path

from backend.cancellation import checkpoint
from backend.security.errors import SecurityError
from backend.security.pathutil import check_plain_name
from backend.security.readrules import is_sensitive_name
from .common import ToolError, ToolResult, identity, sha256_file
from .scan import is_link

MAX_BYTES = 128 * 1024 * 1024
MAX_ITEMS = 200
ZIP_ERRORS = (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, EOFError, ValueError,
              NotImplementedError, RuntimeError, struct.error)


def _allowed(name, policy):
    check_plain_name(name)
    if is_sensitive_name(name) or Path(name).suffix.lower() in policy.config.blocked_extensions:
        raise SecurityError(f"Cannot archive or extract '{name}' because of its name or type.")


def _read(stream, size, output=None, cancel=None):
    digest = hashlib.sha256()
    while True:
        checkpoint()
        if cancel and cancel():
            raise InterruptedError("Cancelled ZIP operation.")
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        size -= len(chunk)
        if size < 0:
            raise SecurityError("The file grew beyond its expected size.")
        digest.update(chunk)
        if output:
            output.write(chunk)
    if size:
        raise SecurityError("Unexpected end of file.")
    return digest.hexdigest()


def _pack(op, policy, source, dest):
    members = []
    total = 0

    def visit(path):
        nonlocal total
        checkpoint()
        if len(members) >= MAX_ITEMS:
            raise SecurityError("ZIP creation supports up to 200 entries.")
        _allowed(path.name, policy)
        policy.check(path, mutating=False, must_exist=True)
        st = path.lstat()
        if is_link(st) or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
            raise SecurityError("ZIP creation only accepts ordinary files and folders.")
        name = path.relative_to(source.parent).as_posix()
        if stat.S_ISDIR(st.st_mode):
            members.append((name + "/", 0, ""))
            children = []
            with os.scandir(path) as it:
                for entry in it:
                    if len(children) + len(members) >= MAX_ITEMS:
                        raise SecurityError("ZIP creation supports up to 200 entries.")
                    children.append(entry.name)
            for child in sorted(children, key=str.casefold):
                visit(path / child)
        else:
            total += st.st_size
            if total > MAX_BYTES:
                raise SecurityError("ZIP contents exceed 128 MiB.")
            members.append((name, st.st_size, sha256_file(path)))

    visit(source)
    return [replace(op, destination=str(dest), detail={**op.detail, "members": members, "bytes": total})]


def _check_directory(stream):
    # Bound central-directory allocation before ZipFile constructs its entry list.
    length = stream.seek(0, os.SEEK_END)
    if length > MAX_BYTES + 2 * 1024 * 1024:
        raise SecurityError("This ZIP exceeds the 130 MiB input limit.")
    stream.seek(max(0, length - 65557))
    tail = stream.read()
    start = tail.rfind(b"PK\x05\x06")
    if start < 0 or len(tail) - start < 22:
        raise SecurityError("Invalid or incomplete ZIP file.")
    count, size, offset = struct.unpack_from("<HII", tail, start + 10)
    if (count > MAX_ITEMS or size > 1024 * 1024 or offset + size != length - len(tail) + start
            or (start >= 20 and tail[start-20:start-16] == b"PK\x06\x07")):
        raise SecurityError("Use a standard ZIP with up to 200 entries and no ZIP64 or split volumes.")
    stream.seek(0)


def _unpack(op, policy, source, dest):
    if not source.is_file() or source.suffix.lower() != ".zip":
        raise SecurityError("Choose an existing ZIP file.")
    steps, dirs, seen = [], set(), set()

    def mkdir(path):
        if path not in dirs:
            if len(steps) >= MAX_ITEMS:
                raise SecurityError("Extraction exceeds the 200 item limit.")
            policy.check(path, mutating=True)
            dirs.add(path)
            steps.append(replace(op, action="create_folder", source=None, destination=str(path), detail={}))

    if dest.is_dir():
        dirs.add(dest)
    else:
        mkdir(dest)
    total = 0
    with source.open("rb") as stream:
        _check_directory(stream)
        with zipfile.ZipFile(stream) as archive:
            for entry in archive.infolist():
                checkpoint()
                name = entry.filename
                parts = name.removesuffix("/").split("/")
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if (name != entry.orig_filename or len(parts) > MAX_ITEMS or entry.flag_bits & 1
                        or mode not in (0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG)
                        or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    raise SecurityError("Only unencrypted, ordinary ZIP files and folders are supported.")
                for part in parts:
                    _allowed(part, policy)
                if os.path.lexists(dest / parts[0]):
                    raise SecurityError(f"'{parts[0]}' already exists. Extract to a new folder.")
                target = policy.check(dest.joinpath(*parts), mutating=True)
                key = str(target).casefold()
                if key in seen:
                    raise SecurityError("The ZIP contains duplicate paths.")
                seen.add(key)
                parent = dest
                for part in parts[:-1]:
                    parent /= part
                    mkdir(parent)
                if entry.is_dir():
                    mkdir(target)
                    continue
                total += entry.file_size
                if total > MAX_BYTES or len(steps) >= MAX_ITEMS:
                    raise SecurityError("Extraction exceeds 128 MiB or 200 items.")
                with archive.open(entry) as data:
                    digest = _read(data, entry.file_size)
                steps.append(replace(op, destination=str(target), detail={
                    **op.detail, "member": name, "bytes": entry.file_size, "hash": digest}))
    return steps


def preview(op, policy):
    source = Path(op.source)
    output = op.detail.get("output")
    packing = op.action == "create_zip"
    stem = source.name if source.is_dir() or (packing and source.suffix.lower() == ".zip") else source.stem
    name = output or (stem + ".zip" if packing else stem)
    check_plain_name(name)
    if packing and not name.lower().endswith(".zip"):
        raise SecurityError("Use a filename ending in .zip.")
    parent = source if packing and source in policy.roots else source.parent
    existing = None
    if not packing and output:
        candidates = {root for root in policy.roots if root.name.casefold() == name.casefold()}
        if (parent / name).is_dir():
            candidates.add(parent / name)
        if len(candidates) > 1:
            raise SecurityError("More than one folder matches. Use a new folder name.")
        if candidates:
            existing = candidates.pop()
    dest = policy.check(existing or parent / name, mutating=existing is None, must_exist=existing is not None)
    if existing is None and os.path.lexists(dest):
        raise SecurityError(f"'{dest}' already exists. Choose another name.")
    try:
        steps = (_pack if packing else _unpack)(op, policy, source, dest)
    except ZIP_ERRORS as exc:
        raise SecurityError(f"Cannot process this ZIP: {exc}") from exc
    if not steps:
        raise SecurityError("The ZIP is empty.")
    return steps


def publish(op, policy, cancel):
    source, dest = Path(op.source), Path(op.destination)
    part = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False, suffix=".part") as out:
            part = Path(out.name)
            if op.action == "create_zip":
                with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
                    for name, size, expected in op.detail["members"]:
                        checkpoint()
                        path = policy.check(source.parent / name, mutating=False, must_exist=True)
                        if name.endswith("/"):
                            archive.mkdir(name)
                            continue
                        with path.open("rb") as data, archive.open(name, "w") as member:
                            if _read(data, size, member, cancel) != expected:
                                raise ToolError("ZIP source changed during compression.")
            else:
                with source.open("rb") as stream:
                    _check_directory(stream)
                    with zipfile.ZipFile(stream) as archive, archive.open(op.detail["member"]) as data:
                        if _read(data, op.detail["bytes"], out, cancel) != op.detail["hash"]:
                            raise ToolError("ZIP contents changed during extraction.")
            out.flush()
            os.fsync(out.fileno())
        digest = sha256_file(part)
        checkpoint()
        policy.check(dest, mutating=True)
        if os.name == "nt":
            os.rename(part, dest)
        else:
            os.link(part, dest)
    except (SecurityError, *ZIP_ERRORS) as exc:
        raise ToolError(str(exc)) from exc
    except InterruptedError:
        raise
    except OSError as exc:
        raise ToolError(f"Could not write ZIP output: {exc}") from exc
    finally:
        if part:
            part.unlink(missing_ok=True)
    return ToolResult(op.action, f"Created {dest}", {"path": str(dest)},
                      undo={"op": "remove_generated", "path": str(dest),
                            "identity": identity(dest), "sha256": digest})
