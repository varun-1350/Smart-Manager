from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum

REMEMBERED_WORDS = frozenset({"it", "that file"})   # references that can mean "the file we just used"


class NLPStatus(str, Enum):
    OK = "ok"
    NEEDS_CLARIFICATION = "needs_clarification"
    UNSUPPORTED = "unsupported"


@dataclass
class Filters:
    condition: str = ""
    minimum: int | None = None
    maximum: int | None = None
    hours: int | None = None
    created: bool = False
    shallow: bool = False
    exclude_name: str = ""
    additional_names: list[str] = field(default_factory=list)
    exclude_type: str = ""
    name_contains: str = ""
    content: str = ""
    whole_word: bool = False
    duplicates: bool = False
    keep: str = ""

    def active(self):
        return self != Filters()


@dataclass
class Entities:
    filters: Filters = field(default_factory=Filters)
    previous: bool = False
    position: int | None = None
    filenames: list[str] = field(default_factory=list)   # report.pdf
    paths: list[str] = field(default_factory=list)       # D:\Work\plan.docx
    relpaths: list[str] = field(default_factory=list)    # Archive\Hello.txt
    names: list[str] = field(default_factory=list)       # folder/item names: Projects
    file_types: list[str] = field(default_factory=list)  # pdf, image, spreadsheet...
    dates: list[str] = field(default_factory=list)       # "October 2026", "last week"
    sort_by: str | None = None                           # largest/smallest/newest/oldest
    destination: str | None = None                       # "to Archive"  (MOVE)
    new_name: str | None = None                          # "rename a to NEW" (RENAME)
    references: list[str] = field(default_factory=list)  # "the rest", "them", "it"
    texts: list[str] = field(default_factory=list)       # text to write (quoted or not)
    edit_op: str | None = None                           # "append" | "replace"
    date_field: str | None = None                        # "created" | "modified"
    locations: list[str] = field(default_factory=list)   # "in Downloads", "in D:\Work"
    item_kind: str | None = None                         # "file" | "folder"  ("list files")
    recent: str | None = None                            # "created" | "modified" ("recently ...")

    limit: int | None = None                             # "five largest", "top 3"
    order: str | None = None                             # size_desc ... name_asc
    answer: str | None = None                            # "count" | "total_size"
    details: bool = False                                # "with dates", "with sizes"
    info: list[str] = field(default_factory=list)        # asked: size, created, modified, type

    deep: bool = False                                   # "including subfolders"

    def has_target(self, has_previous: bool = False, has_subject: bool = False) -> bool:
        """True if the user pointed at something to act on.

        'the rest', 'it', 'the largest' count when an EARLIER step of the same request can
        supply them. 'it' / 'that file' also count when the conversation remembers a file."""
        explicit = (self.filenames or self.paths or self.relpaths or self.names
                    or self.file_types or self.texts)
        implicit = has_previous and (self.references or self.sort_by)
        remembered = has_subject and bool(set(self.references) & REMEMBERED_WORDS)
        return bool(explicit or implicit or remembered)


@dataclass
class ClauseResult:
    text: str
    status: NLPStatus
    intent: str | None          # a guess when status != OK. Never act on it.
    confidence: float
    margin: float
    entities: Entities
    negated_actions: list[str] = field(default_factory=list)
    reason: str = ""            # message to show the user when status != OK


@dataclass
class NLPResult:
    original: str
    status: NLPStatus
    clauses: list[ClauseResult]

    def to_dict(self) -> dict:
        return asdict(self)
