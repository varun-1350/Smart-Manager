from __future__ import annotations

import re

from .result import Entities

_EXT = (r"(?:pdf|docx?|xlsx?|pptx?|txt|csv|rtf|odt|png|jpe?g|gif|bmp|webp|svg|"
        r"mp3|wav|mp4|mkv|avi|mov|zip|rar|7z|py|json|md|exe|log|"
        r"html?|xml|ya?ml|ini|cfg|js|css|sql|tex|epub|heic|tiff?|ico|tar|gz)")

# "quoted text" or 'quoted text' (the lookarounds keep don't / it's out)
_QUOTED = re.compile(r'"([^"]+)"|(?<!\w)\'([^\']+)\'(?!\w)')
# C:\folder\file or C:/folder/file (no spaces unless the path was quoted)
_PATH = re.compile(r'(?<!\w)[A-Za-z]:[\\/][^\s"<>|?*]*')
_PATH_START = re.compile(r"^[A-Za-z]:[\\/]")
# bare filename with a known extension: report.pdf, my.report.v2.docx
_FILENAME = re.compile(
    rf"(?<![\w\\/.])[\w\-()]+(?:\.[\w\-()]+)*\.{_EXT}(?!\w)", re.IGNORECASE
)
_FILENAME_FULL = re.compile(rf'[^\\/:*?"<>|]+\.{_EXT}', re.IGNORECASE)
# folder-qualified file: Archive\Hello.txt or Docs/report.pdf
_RELPATH = re.compile(
    rf"(?<![\w\\/.:])(?:[\w\-()]+[\\/])+[\w\-()]+(?:\.[\w\-()]+)*\.{_EXT}(?!\w)", re.IGNORECASE
)
_RELPATH_FULL = re.compile(
    rf'(?:[^\\/:*?"<>|]+[\\/])+[^\\/:*?"<>|]+\.{_EXT}', re.IGNORECASE
)

# "to Archive", "into the Documents folder", 'to "My Backup"', "to D:\Backup"
_DEST = re.compile(
    r"\b(?:to|into)\s+(?:the\s+|my\s+)?(?:folder\s+)?"
    r'(?:"([^"]+)"|\'([^\']+)\'|([A-Za-z]:[\\/][^\s"<>|?*]*)|([\w\-.]+))',
    re.IGNORECASE,
)
_DEST_STOP = {
    "it", "them", "there", "here", "a", "an", "the", "me", "my", "this", "that",
    "these", "those", "recycle", "trash", "bin", "clipboard",
    "delete", "remove", "copy", "move", "open", "find", "search", "list",
    "show", "create", "make", "get", "trash", "erase", "see", "check", "know", "be",
}

# "named X" / "called X" / "folder X"
_NAMED = re.compile(
    r'\b(?:named|called)\s+(?:"([^"]+)"|\'([^\']+)\'|([\w\-.]+))', re.IGNORECASE
)
_FOLDER = re.compile(
    r"\b(?:folder|directory)\s+"
    r"(?!(?:named|called|in|to|into|on|at|for|with|and|from)\b)"
    r'(?:"([^"]+)"|([\w\-.]+))',
    re.IGNORECASE,
)

_LOCATION = re.compile(
    r"\b(?:in|inside|within|under|from)\s+(?:the\s+|my\s+)?(?:folder\s+|directory\s+)?"
    r'(?:"([^"]+)"|\'([^\']+)\'|([A-Za-z]:[\\/][^\s"<>|?*]*)|([\w\-.]+(?:[\\/][\w\-.]+)*))',
    re.IGNORECASE,
)
# "in this folder", "in order to", "in my computer" are not places we can look
_LOC_STOP = frozenset({
    "it", "them", "this", "that", "these", "those", "there", "here", "the", "a", "an",
    "my", "and", "then", "all", "computer", "pc", "laptop", "system", "order", "case",
    "total", "folder", "directory", "current", "same", "everywhere", "anywhere",
    "file", "files", "last", "previous", "recent",
    "subfolder", "subfolders", "subdirectory", "subdirectories",
    "recycle", "trash", "bin", "clipboard",
})

_DATE_FIELD = re.compile(r"\b(created|modified|edited|changed|updated)\b", re.IGNORECASE)

_SORT = re.compile(
    r"\b(largest|biggest|smallest|newest|latest|most\s+recent|recent|oldest)\b",
    re.IGNORECASE,
)
_SORT_MAP = {
    "largest": "largest", "biggest": "largest", "smallest": "smallest",
    "newest": "newest", "latest": "newest", "most recent": "newest",
    "recent": "newest", "oldest": "oldest",
}

_RENAME = re.compile(r"\b(?:renam\w*|retitl\w*|change\s+the\s+name)\b", re.IGNORECASE)
_PLACE = re.compile(r"\b(?:put|place|drop|stash|stick)\b", re.IGNORECASE)
_AS = re.compile(r'\bas\s+(?:"([^"]+)"|\'([^\']+)\'|([\w\-.]+))', re.IGNORECASE)
_EDIT_APPEND = re.compile(r"\b(?:add|append|write|insert)\b", re.IGNORECASE)
_EDIT_REPLACE = re.compile(r"\b(?:replace|substitute)\b", re.IGNORECASE)
_EDIT_ANY = re.compile(r"\b(?:add|append|write|insert|replace|substitute|edit)\b", re.IGNORECASE)
_HAS_EXT = re.compile(rf"\.{_EXT}$", re.IGNORECASE)

# "recently created files", "recent files", "latest files"
_RECENT = re.compile(r"\b(?:recent|recently|latest|newest)\b", re.IGNORECASE)
_CREATED = re.compile(r"\b(?:creat\w*|made|added)\b", re.IGNORECASE)
_KIND_FILES = re.compile(r"\bfiles\b", re.IGNORECASE)
_KIND_FOLDERS = re.compile(r"\b(?:folders|directories|subfolders)\b", re.IGNORECASE)
# "including subfolders", "recursively": look inside folders, not only at the top level
_DEEP = re.compile(
    r"\b(?:including|and|with|plus|inside|in)\s+(?:all\s+|any\s+|the\s+|its\s+|their\s+)?"
    r"sub-?(?:folders?|directories|directory)\b|\brecursive(?:ly)?\b", re.IGNORECASE)

# ---- questions about files: how many, how big, "the five largest", sorted by ... ----
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
              "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUM = r"(\d{1,3}|" + "|".join(_NUM_WORDS) + r")"
_RANK = r"(?:largest|biggest|smallest|newest|latest|oldest)"
_RANK_WORD = re.compile(rf"\b{_RANK}\b", re.IGNORECASE)
_LIMIT_TOP = re.compile(rf"\btop\s+{_NUM}\b", re.IGNORECASE)
_LIMIT_BEFORE = re.compile(rf"\b{_NUM}\s+(?:most\s+recent\s+|recent\s+)?{_RANK}\b", re.IGNORECASE)
_LIMIT_AFTER = re.compile(rf"\b{_RANK}\s+{_NUM}\b", re.IGNORECASE)
_FIRST_ORDER = re.compile(rf"\b{_RANK}\s+first\b", re.IGNORECASE)
_PLURAL_ITEMS = re.compile(
    r"\b(?:files|folders|items|pdfs|images|photos|pictures|documents|videos|songs|"
    r"spreadsheets|presentations)\b", re.IGNORECASE)
_ORDER_BY = re.compile(
    r"\b(?:sort(?:ed)?|order(?:ed)?|arrange(?:d)?|rank(?:ed)?)\b.{0,40}?"
    r"\bby\s+(?:the\s+)?(size|name|date|time|modified|created|creation)\b", re.IGNORECASE)
_ASC = re.compile(r"\b(?:ascending|asc|smallest\s+first|oldest\s+first|least\s+recent|a\s+to\s+z)\b",
                  re.IGNORECASE)
_COUNT = re.compile(r"\b(?:how\s+many|count|number\s+of)\b", re.IGNORECASE)
_TOTAL = re.compile(r"\b(?:total|combined|overall)\s+(?:size|space)\b|"
                    r"\bhow\s+much\s+(?:space|storage)\b", re.IGNORECASE)
_DETAILS = re.compile(
    r"\bwith\s+(?:their\s+|the\s+)?(?:dates?|sizes?|details|times?|timestamps?)\b|"
    r"\bshow\s+(?:me\s+)?(?:the\s+)?(?:dates?|sizes?)\b|\b(?:details|detailed)\b", re.IGNORECASE)
_INFO = (
    ("size", re.compile(r"\b(?:size|sizes|how\s+(?:big|large)|bytes)\b", re.IGNORECASE)),
    ("type", re.compile(r"\b(?:file\s+type|type|extension|what\s+kind)\b", re.IGNORECASE)),
    ("created", re.compile(r"\b(?:created|creation)\b", re.IGNORECASE)),
    ("modified", re.compile(r"\b(?:modified|edited|changed|updated)\b", re.IGNORECASE)),
)
_WHEN = re.compile(r"\b(?:when|dates?)\b", re.IGNORECASE)


def _to_count(token: str) -> int | None:
    n = int(token) if token.isdigit() else _NUM_WORDS[token.lower()]
    return n if 1 <= n <= 100 else None


def _find_limit(work: str) -> int | None:
    """'the five largest', 'top 3', 'largest three' -> that number. 'the largest file' -> 1."""
    m = _LIMIT_TOP.search(work) or _LIMIT_BEFORE.search(work) or _LIMIT_AFTER.search(work)
    if m:
        return _to_count(m.group(1))
    if (_RANK_WORD.search(work) and not _FIRST_ORDER.search(work)
            and not _PLURAL_ITEMS.search(work)):
        return 1                      # singular, like "the largest file"
    return None


def _find_order(work: str, recent: str | None) -> str | None:
    by = _ORDER_BY.search(work)
    if by:
        key, asc = by.group(1).lower(), bool(_ASC.search(work))
        if key == "size":
            return "size_asc" if asc else "size_desc"
        if key == "name":
            return "name_asc"
        stem = "created" if key in ("created", "creation") else "modified"
        return f"{stem}_asc" if asc else f"{stem}_desc"
    rank = _RANK_WORD.search(work)
    word = rank.group(0).lower() if rank else None
    if word in ("largest", "biggest"):
        return "size_desc"
    if word == "smallest":
        return "size_asc"
    created = recent == "created" or bool(_CREATED.search(work))
    if word in ("newest", "latest") or recent:
        return "created_desc" if created else "modified_desc"
    if word == "oldest":
        return "created_asc" if created else "modified_asc"
    return None


def _find_info(work: str) -> list[str]:
    out = [name for name, rx in _INFO if rx.search(work)]
    if _WHEN.search(work) and not ({"created", "modified"} & set(out)):
        out += ["created", "modified"]          # "when was it?" means both dates
    return out

_MONTHS = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
           r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_UNITS = r"(?:days?|weeks?|months?|years?)"
_REL = (rf"(?:today|yesterday|(?:this|last)\s+(?:week|month|year)|"
        rf"(?:last|past)\s+\d+\s+{_UNITS}|(?:older|newer)\s+than\s+\d+\s+{_UNITS})")
_DATE = re.compile(
    rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}"
    rf"|{_MONTHS}\s+\d{{4}}"
    rf"|{_MONTHS}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTHS}(?:\s+\d{{4}})?"
    rf"|{_REL})\b",
    re.IGNORECASE,
)

_REFERENCE = re.compile(
    r"\b(the\s+rest|the\s+remaining|the\s+others|those|them|these|"
    r"the\s+file\s+i\s+(?:just\s+)?(?:created|made|opened|edited|wrote)|"
    r"the\s+(?:last|previous)\s+file|this\s+file|that\s+file|its|it)\b",
    re.IGNORECASE,
)

# phrases like "in Downloads" / "to the Pictures folder": blanked before file-type
# detection so a folder called Pictures isn't mistaken for "image files"
_LOCATION_PHRASE = re.compile(
    r"\b(?:in|inside|from|to|into|of|under|within)\s+(?:the\s+|my\s+)?[\w\-.]+",
    re.IGNORECASE,
)

_FILE_TYPE_WORDS = {
    "pdf": "pdf", "pdfs": "pdf",
    "image": "image", "images": "image", "photo": "image", "photos": "image",
    "picture": "image", "pictures": "image", "png": "image", "jpg": "image",
    "jpeg": "image",
    "doc": "document", "docs": "document", "docx": "document",
    "document": "document", "documents": "document",
    "excel": "spreadsheet", "spreadsheet": "spreadsheet",
    "spreadsheets": "spreadsheet", "xlsx": "spreadsheet", "csv": "spreadsheet",
    "ppt": "presentation", "pptx": "presentation", "presentation": "presentation",
    "presentations": "presentation",
    "txt": "text",
    "video": "video", "videos": "video", "mp4": "video",
    "music": "audio", "song": "audio", "songs": "audio", "mp3": "audio",
    "audio": "audio",
    "zip": "archive",
}
_FILE_TYPE_WORDS.update({ext: "." + ext for ext in (
    "png jpg jpeg gif bmp webp svg doc docx xls xlsx csv ppt pptx txt mp4 mp3 zip "
    "md log json rtf odt wav mkv avi mov rar heic tiff py xml html").split()})
_FILE_TYPE_WORDS.update({ext + "s": "." + ext for ext in ("png", "jpg", "jpeg", "gif", "csv", "zip")})
_FILE_TYPE = re.compile(
    r"\b(" + "|".join(sorted(_FILE_TYPE_WORDS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

# --- text to write without quotes: "write hii in Hello.txt", "append hello to that file" ---
_APPEND_VERB = re.compile(
    r"\b(?:add|append|write|insert|type)\s+"
    r"(?:(?:the\s+)?(?:text|line|words?)\s+|a\s+line\s+)?", re.IGNORECASE)
_PREP = re.compile(r"\s+(?:to|into|in|at\s+the\s+end\s+of)\s+", re.IGNORECASE)
_REF_TARGET = r"(?:(?:the|that|this|my)\s+)?(?:(?:last|previous)\s+)?(?:file|it)"
_NAME_TARGET = (rf"(?:the\s+(?:file\s+)?)?"
                rf"(?:{_PATH.pattern}|{_RELPATH.pattern}|{_FILENAME.pattern})")
_TARGET_TAIL = re.compile(
    rf"(?:{_REF_TARGET}|{_NAME_TARGET})"
    r"(?:\s+(?:in|inside|from|under|within)\s+(?:the\s+)?[\w\-.\\/]+(?:\s+folder)?)?\s*[.!]?",
    re.IGNORECASE,
)
_PRONOUNS = frozenset({"it", "that", "this", "them", "those", "these"})


def _blank(text: str, pattern: re.Pattern) -> str:
    """Replace matches with spaces of equal length (keeps other offsets intact)."""
    return pattern.sub(lambda m: " " * len(m.group(0)), text)


def _dedupe(items: list[str]) -> list[str]:
    seen, out = set(), []
    for item in items:
        key = item.casefold()
        if item and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _clean(value: str) -> str:
    return value.strip().strip(".,;:!?").strip()


def _norm_ref(value: str) -> str:
    v = " ".join(value.lower().split())
    if v.startswith("the file i") or v in ("the last file", "the previous file", "this file"):
        return "that file"
    return "it" if v == "its" else v


def quoted_spans(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _QUOTED.finditer(text)]


def blank_quoted(text: str) -> str:
    """Hide 'quoted text' so it can't be mistaken for commands or entities."""
    return _blank(text, _QUOTED)


def _inside(m: re.Match, spans: list[tuple[int, int]]) -> bool:
    return any(s <= m.start() < e for s, e in spans)


def _unquoted_payload_span(text: str) -> tuple[int, int] | None:
    """The text to write in 'write hii in Hello.txt'. Only when NOTHING is quoted and the
    rest of the sentence is clearly a file (a name, a path, 'it', 'that file')."""
    if _QUOTED.search(text):
        return None
    verb = _APPEND_VERB.search(text)
    if not verb:
        return None
    start = verb.end()
    for prep in _PREP.finditer(text, start):
        payload = text[start:prep.start()]
        if (payload.strip() and len(payload) <= 500
                and payload.strip().lower() not in _PRONOUNS
                and _TARGET_TAIL.fullmatch(text[prep.end():].strip())):
            return start, prep.start()
    return None


def _find_destination(text: str) -> str | None:
    spans = quoted_spans(text)
    found = None
    for m in _DEST.finditer(text):
        if _inside(m, spans):       # "to Archive" inside a quoted payload is not a destination
            continue
        value = next(g for g in m.groups() if g is not None)
        value = _clean(value) if m.group(4) or m.group(3) else value.strip()
        if value and value.casefold() not in _DEST_STOP:
            found = value  # keep the LAST valid match: "move a to b"
    return found


def _find_locations(text: str) -> list[str]:
    spans = quoted_spans(text)
    masked = _blank(text, _DATE)        # "in October 2026" is a date, not a place
    found: list[str] = []
    for m in _LOCATION.finditer(masked):
        if _inside(m, spans):           # words inside a quoted payload are data
            continue
        value = next(g for g in m.groups() if g is not None)
        if m.group(3) or m.group(4):    # unquoted: trim sentence punctuation
            value = value.rstrip(",;:!?)")
            if value.endswith(".") and value.strip("."):
                value = value.rstrip(".")   # "Downloads." -> "Downloads", but ".." stays
        value = value.strip()
        if not value or value.casefold() in _LOC_STOP or _HAS_EXT.search(value):
            continue                    # empty, vague, or a FILE ("in notes.txt")
        found.append(value)
    return _dedupe(found)


def mask_entities(text: str) -> str:
    """Replace filenames/paths/quoted text with fixed tokens for the classifier,
    so the model learns *verbs*, not specific filenames."""
    span = _unquoted_payload_span(text)
    if span:                            # unquoted text to write looks the same as quoted text
        text = text[:span[0]] + " quotedtoken " + text[span[1]:]
    text = _QUOTED.sub(" quotedtoken ", text)
    text = _PATH.sub(" pathtoken ", text)
    text = _RELPATH.sub(" pathtoken ", text)
    return _FILENAME.sub(" filetoken ", text)


def extract_entities(text: str) -> Entities:
    ent = Entities()
    names: list[str] = []

    # 0. unquoted text to write is data, like quoted text: hide it from every other rule
    span = _unquoted_payload_span(text)
    if span:
        ent.texts.append(text[span[0]:span[1]].strip())
        ent.edit_op = "append"
        text = text[:span[0]] + " " * (span[1] - span[0]) + text[span[1]:]

    # 1. destination + locations + names, from the ORIGINAL text so quoted values are visible
    ent.destination = _find_destination(text)
    ent.locations = _find_locations(text)
    spans = quoted_spans(text)
    for m in _NAMED.finditer(text):
        if not _inside(m, spans):
            names.append(_clean(next(g for g in m.groups() if g)))
    for m in _FOLDER.finditer(text):
        if not _inside(m, spans):
            names.append(_clean(next(g for g in m.groups() if g)))

    # 2. quoted values: keep EXACT text (spaces and casing)
    for m in _QUOTED.finditer(text):
        value = (m.group(1) or m.group(2)).strip()
        if _PATH_START.match(value):
            ent.paths.append(value)
        elif _RELPATH_FULL.fullmatch(value):
            ent.relpaths.append(value)
        elif _FILENAME_FULL.fullmatch(value):
            ent.filenames.append(value)
        else:
            ent.texts.append(value)   # quoted text: a payload (EDIT) or a quoted name
    work = _blank(text, _QUOTED)

    # 3. unquoted paths, folder-qualified files, then bare filenames (casing preserved)
    for m in _PATH.finditer(work):
        ent.paths.append(m.group(0).rstrip(".,;:!?)"))
    work = _blank(work, _PATH)
    for m in _RELPATH.finditer(work):
        ent.relpaths.append(m.group(0))
    work = _blank(work, _RELPATH)
    for m in _FILENAME.finditer(work):
        ent.filenames.append(m.group(0))
    work = _blank(work, _FILENAME)

    # 4. dates, sort order, references
    ent.dates = [m.group(0) for m in _DATE.finditer(work)]
    field_match = _DATE_FIELD.search(work)
    if ent.dates and field_match:
        ent.date_field = "created" if field_match.group(1).lower() == "created" else "modified"
    sort = _SORT.search(work)
    if sort:
        ent.sort_by = _SORT_MAP[" ".join(sort.group(1).lower().split())]
    ent.references = [_norm_ref(m.group(1)) for m in _REFERENCE.finditer(work)]

    # 4b. verbs that change what "to X" means (checked on `work`: quotes are blanked)
    if _RENAME.search(work):
        as_match = _AS.search(text)
        ent.new_name = ent.destination or (
            _clean(next(g for g in as_match.groups() if g)) if as_match else None
        )
        ent.destination = None   # RENAME: "to X" is a new name, not a folder
    if _EDIT_ANY.search(work):
        if _EDIT_REPLACE.search(work):
            ent.edit_op = "replace"
        elif _EDIT_APPEND.search(work):
            ent.edit_op = "append"
        if ent.destination and _HAS_EXT.search(ent.destination):
            ent.destination = None   # "append 'x' to notes.txt": that is the FILE

    # 4c. "put X in Archive": with these verbs, "in <folder>" is where the file goes
    if not ent.destination and len(ent.locations) == 1 and _PLACE.search(work):
        ent.destination, ent.locations = ent.locations[0], []

    # 4d. "list files", "list folders", "recently created files"
    ent.deep = bool(_DEEP.search(work))
    kind_text = _blank(work, _DEEP)        # "including subfolders" doesn't mean "folders only"
    has_files, has_folders = bool(_KIND_FILES.search(kind_text)), bool(_KIND_FOLDERS.search(kind_text))
    if has_files != has_folders:
        ent.item_kind = "file" if has_files else "folder"
    if _RECENT.search(work):
        ent.recent = "created" if _CREATED.search(work) else "modified"

    # 4e. questions about files: how many, how big, "the five largest", sorted by ...
    ent.answer = ("total_size" if _TOTAL.search(work)
                  else "count" if _COUNT.search(work) else None)
    ent.details = bool(_DETAILS.search(work))
    ent.info = _find_info(work)
    ent.order = _find_order(work, ent.recent)
    ent.limit = _find_limit(work)

    # 5. file types, after removing "in X" / "to X" / "folder X" phrases
    typed = _blank(work, _LOCATION_PHRASE)
    typed = _blank(typed, _FOLDER)
    typed = _blank(typed, _NAMED)
    ent.file_types = [_FILE_TYPE_WORDS[m.group(1).lower()]
                      for m in _FILE_TYPE.finditer(typed)]
    # "PNG images" is a restriction, not a union of PNG and all images.
    for group, formats in (("image", "png jpg jpeg gif bmp webp svg heic tiff"),
                           ("document", "doc docx rtf odt"), ("spreadsheet", "xls xlsx csv"),
                           ("video", "mp4 mkv avi mov"), ("audio", "mp3 wav")):
        if group in ent.file_types and any("." + x in ent.file_types for x in formats.split()):
            ent.file_types = [t for t in ent.file_types if t != group]

    # 6. destination / new name / folders are NOT sources: remove them from the source lists
    ent.names = names
    reserved = {v.casefold() for v in (ent.destination, ent.new_name, *ent.locations) if v}
    if reserved:
        ent.paths = [p for p in ent.paths if p.casefold() not in reserved]
        ent.relpaths = [p for p in ent.relpaths if p.casefold() not in reserved]
        ent.filenames = [f for f in ent.filenames if f.casefold() not in reserved]
        ent.names = [n for n in ent.names if n.casefold() not in reserved]
        ent.texts = [t for t in ent.texts if t.casefold() not in reserved]

    # 7. tidy up. `texts` is NOT de-duplicated: replace 'a' with 'a' needs both
    ent.filenames = _dedupe(ent.filenames)
    ent.paths = _dedupe(ent.paths)
    ent.relpaths = _dedupe(ent.relpaths)
    ent.names = _dedupe(ent.names)
    ent.file_types = _dedupe(ent.file_types)
    ent.dates = _dedupe(ent.dates)
    ent.references = _dedupe(ent.references)
    return ent
