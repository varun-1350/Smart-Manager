"""Publish complete local artifacts without truncating the previous version."""
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def staged_file(destination):
    destination = Path(destination)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as fh:
        staging = Path(fh.name)
    try:
        yield staging
        with staging.open("rb+") as fh:
            os.fsync(fh.fileno())
        os.replace(staging, destination)
    finally:
        staging.unlink(missing_ok=True)
