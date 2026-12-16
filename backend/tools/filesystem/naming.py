from __future__ import annotations

import os
from pathlib import Path


def free_name(folder, name: str, *, exists=os.path.lexists) -> str:
    """'a.pdf' -> 'a (2).pdf' if the folder already has a.pdf. Never returns a name that exists."""
    folder = Path(folder)
    if not exists(folder / name):
        return name
    stem, suffix = os.path.splitext(name)
    n = 2
    while exists(folder / f"{stem} ({n}){suffix}"):
        n += 1
        if n > 10_000:
            raise OSError("Couldn't find a free name.")
    return f"{stem} ({n}){suffix}"