from __future__ import annotations

from dataclasses import dataclass

from backend.security.errors import SecurityError


def name_key(name: str) -> str:
    """Two names are 'the same' if only case, spacing or _/- differ."""
    return " ".join(name.replace("_", " ").replace("-", " ").casefold().split())


@dataclass(frozen=True)
class Candidate:
    path: str
    parent: str
    name: str
    found_in: str          # "your workspace" | "in Documents" | "on drive D:\"
    match: str             # "exact" | "close"
    score: float
    modified: float
    items: int | None
    items_capped: bool = False


@dataclass(frozen=True)
class FolderChoice:
    name: str
    key: str
    kind: str              # "conflict" | "uncertain"
    message: str
    candidates: tuple[Candidate, ...]


class AmbiguousFolder(SecurityError):
    """Only the user can settle this. It is a SecurityError, so code that doesn't know about
    choices still sees an ordinary refusal with a readable message."""

    def __init__(self, choice: FolderChoice, detail: str):
        super().__init__(detail)
        self.choice = choice

@dataclass(frozen=True)
class ClashCandidate:
    source: str            # the file being moved
    existing: str          # what is already at the destination
    existing_is_dir: bool
    existing_size: int | None
    existing_modified: float
    source_size: int | None
    source_modified: float
    suggested_name: str    # what "keep both" would call it


@dataclass(frozen=True)
class NameClash:
    count: int
    clashes: tuple[ClashCandidate, ...]     # at most MAX_SHOWN, for display
    shown: int
    message: str