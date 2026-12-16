"""Extract supported restrictions before the generic location and target patterns run."""
import re
from decimal import Decimal

from .entity_extractor import blank_quoted, _FILE_TYPE_WORDS, _FILENAME, _PATH, _QUOTED, _DATE
from .result import Filters

_HELP = re.compile(
    r"\b(?:how (?:do|can|would|should|could) (?:i|we|you)|how to|what (?:would|will|happens?)"
    r".{0,60}\bif|what if|would be (?:deleted|moved|renamed)|explain how|teach me|"
    r"how (?:i|we) (?:can|could|would|should)|simulate|dry[ -]?run|pretend|hypothetically|instructions for)\b", re.I)
_AMOUNT = r"(\d{1,12}(?:\.\d{1,6})?)\s*(bytes?|[kmgt]i?b|b)\b"
_RANGE = re.compile(r"\bbetween\s+" + _AMOUNT + r"\s+and\s+" + _AMOUNT, re.I)
_SIZE = re.compile(r"(?:\b(equal to|exactly|larger than|bigger than|over|above|more than|smaller than|under|"
                   r"below|less than|at least|at most|no more than|no less than)\s+|([<>]=?)\s*)"
                   + _AMOUNT, re.I)
_HOURS = re.compile(r"\b(?:(modified|created|updated)\s+)?(?:in|within|during)?\s*"
                    r"(?:the\s+)?(?:last|past)\s+(\d{1,5})\s+(?:hours?|hrs?)\b", re.I)
_SHALLOW = re.compile(r"\b(?:without (?:looking in |searching )?|excluding |except |no )subfolders\b"
                      r"|\b(?:top[ -]level only|non[ -]?recursive(?:ly)?)\b", re.I)
_EXCEPT = re.compile(r"\b(?:except(?: for)?|excluding|but not|other than|apart from|without)\s+"
                     r"(?:the\s+)?(?:folder\s+)?([\w.-]+|#+)(?=\s+(?:in|from|to|into|under)\s|[.!?]*\s*$)", re.I)
_CONTENT = re.compile(r"\b(?:containing |with (?=the (?:word|text) ))(?:the (word|text) )?([\w-]+|#+)( in the name)?"
                      r"(?=\s+in\s+|[.!?]*\s*$)", re.I)


def help_request(text):
    return bool(_HELP.search(blank_quoted(text)))


_BULK_WORDS = frozenset((
    "please can could would you i want need to kindly copy move transfer relocate put shift send "
    "delete trash remove recycle discard erase all every only my the a an files file folders folder "
    "items item in inside from into under out of and including subfolders subdirectories recursively "
    "with its their modified updated created changed on during within largest smallest biggest "
    "newest oldest latest find show list locate search for me get"
).split())


def check_bulk_words(clean, entities):
    """Reject unaccounted qualifiers before planning a broad filesystem change."""
    text = _FILENAME.sub(" ", _PATH.sub(" ", blank_quoted(clean)))
    text = _DATE.sub(" ", text)
    for name in [*entities.locations, entities.destination]:
        if name:
            text = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", " ", text, flags=re.I)
    for word in re.findall(r"[\w-]+", text.casefold()):
        if word in _BULK_WORDS or _FILE_TYPE_WORDS.get(word) in entities.file_types:
            continue
        if word in ("images", "photos", "pictures", "documents", "spreadsheets", "videos") and any(
                t.startswith(".") for t in entities.file_types):
            continue
        raise ValueError(f"I couldn't verify the restriction “{word}”. Please name the files or simplify the request.")


def _bytes(n, unit):
    unit = unit.lower()
    power = "kmgt".index(unit[0]) + 1 if unit[0] in "kmgt" else 0
    value = Decimal(n) * (1024 if "i" in unit else 1000) ** power
    if int(value) != value:
        raise ValueError("Please specify a whole number of bytes.")
    return int(value)


def extract_constraints(text):
    f = Filters()
    def visible():
        # Leave character offsets intact, including multiple spaces inside a filename.
        def hide(m):
            return "#" * len(m[0])
        return _PATH.sub(hide, _QUOTED.sub(hide, text))

    def remove(match):
        nonlocal text
        text = text[:match.start()] + " " + text[match.end():]

    def literal(match, group):
        start, end = match.span(group)
        original = text[start:end]
        if match[group].startswith("#"):
            if not _QUOTED.fullmatch(original) or not original[1:-1].strip():
                raise ValueError("Please give one name or phrase in quotes.")
            return original[1:-1]
        return original

    if re.match(r"^(?:delete|remove)\b.*\bduplicates?\b", visible(), re.I):
        keep = re.search(r"\s+keep(?:ing)? (?:the )?(oldest|newest|latest|first|#+|[\w.-]+\.\w+)\s*[.!?]*$", visible(), re.I)
        f.keep = "oldest"
        if keep:
            value = literal(keep, 1).casefold()
            f.keep = {"oldest":"oldest", "newest":"newest", "latest":"newest",
                      "first":"first"}.get(value, "name=" + value)
            remove(keep)
    condition = re.search(r"(?<=\s)(?:only )?(?:where|if)\b\s*", visible(), re.I)
    if condition:
        from .conditions import compile_condition
        expression = text[condition.end():].strip().rstrip(".!?")
        if not re.fullmatch(r"(?:it is |they are )?(?:not )?empty", expression, re.I) and not re.fullmatch(
                r"(?:its )?size is " + _AMOUNT, expression, re.I):
            compile_condition(expression)
            f.condition = expression
            text = text[:condition.start()].strip()
    m = _SHALLOW.search(visible())
    if m:
        f.shallow = True
        remove(m)
    # A conditional prefix is valid only immediately before a supported size predicate.
    m = re.search(r"\b(?:(?:only )?if\s+(?:(?:it is|they are|size is|its size is)\s+)?|"
                  r"(?:that|which)\s+(?:are|is)\s+)", visible(), re.I)
    if m and (_SIZE.match(visible(), m.end()) or _RANGE.match(visible(), m.end())):
        remove(m)
    elif m and re.fullmatch(_AMOUNT + r"[.!?]*", visible()[m.end():], re.I):
        text = text[:m.start()] + "exactly " + text[m.end():]
    elif m and re.fullmatch(r"(?:not )?empty[.!?]*", visible()[m.end():], re.I):
        text = text[:m.start()] + ("over 0 bytes" if visible()[m.end():].lower().startswith("not") else "exactly 0 bytes")
    m = _RANGE.search(visible())
    if m:
        f.minimum, f.maximum = _bytes(m[1], m[2]), _bytes(m[3], m[4])
        remove(m)
    else:
        matches = list(_SIZE.finditer(visible()))
        if len(matches) > 2 or (len(matches) == 2 and
                text[matches[0].end():matches[1].start()].strip().lower() != "and"):
            raise ValueError("Use a lower and an upper size limit joined by 'and'.")
        for m in reversed(matches):
            op, amount = (m[1] or m[2]).lower(), _bytes(m[3], m[4])
            if op in ("equal to", "exactly"):
                if len(matches) != 1:
                    raise ValueError("Give just one exact size.")
                f.minimum = f.maximum = amount
            elif op in ("larger than", "bigger than", "more than", "above", "over", ">"):
                f.minimum = max(f.minimum or 0, amount + 1)
            elif op in ("at least", "no less than", ">="):
                f.minimum = max(f.minimum or 0, amount)
            else:
                high = amount if op in ("at most", "no more than", "<=") else amount - 1
                f.maximum = min(f.maximum, high) if f.maximum is not None else high
        if matches:
            text = text[:matches[0].start()] + " " + text[matches[-1].end():]
    if f.maximum is not None and f.maximum < (f.minimum or 0):
        raise ValueError("That size range cannot match a file.")
    m = _HOURS.search(visible())
    if m:
        f.hours = int(m[2])
        if not f.hours:
            raise ValueError("Please specify at least one hour.")
        f.created = (m[1] or "").lower() == "created"
        remove(m)
    # Multiple exclusions need exact filenames. Ambiguous stems remain a clarification.
    multi = re.search(r"\b(?:except(?: for)?|excluding|but not)\s+"
                      r"([\w.-]+\.\w+(?:(?:,\s*|\s+and\s+)[\w.-]+\.\w+){1,19})"
                      r"(?=\s+(?:in|from|to|into)\s+|[.!?]*\s*$)", visible(), re.I)
    if multi:
        names = re.split(r",\s*|\s+and\s+", multi[1].casefold())
        f.exclude_name, f.additional_names = names[0], names[1:]
        remove(multi)
    m = _EXCEPT.search(visible())
    if m:
        if multi:
            raise ValueError("Use a single list of filenames to exclude.")
        value = literal(m, 1).casefold().rstrip(".")
        if value in ("", "the", "all", "it", "them", "those", "files", "folders",
                     "newest", "latest", "oldest", "smallest", "largest", "first", "last",
                     "biggest", "recent", "today", "yesterday", "duplicates"):
            raise ValueError("Which file, folder or type should I exclude?")
        if value.lstrip(".") in _FILE_TYPE_WORDS and "folder " not in m[0].lower() and not m[1].startswith("#"):
            f.exclude_type = _FILE_TYPE_WORDS[value.lstrip(".")]
        elif value.startswith(".") and not m[1].startswith("#"):
            raise ValueError("Please specify a supported file type or quote the full filename.")
        else:
            f.exclude_name = value
        remove(m)
    m = _CONTENT.search(visible())
    if m:
        if m[3]:
            f.name_contains = literal(m, 2)
        else:
            f.content = literal(m, 2)
            f.whole_word = (m[1] or "").lower() == "word"
        remove(m)
    duplicate = re.search(r"\bduplicates?\b(?!\.)", visible(), re.I)
    if duplicate and re.match(r"^(?:find|list|show|search|delete|remove)\b", text, re.I):
        f.duplicates = True
        remove(duplicate)
    if f.keep and not f.duplicates:
        raise ValueError("Please specify the duplicate files and their folder.")
    remainder = _FILENAME.sub(" ", visible())
    if re.search(r"\bduplicates?\b", remainder, re.I):
        raise ValueError("To move duplicates, first find them and select specific files. Request cleanup separately.")
    if re.search(r"\b(?:except|excluding|exclude|without|unless|if|but not|other than|apart from|"
                 r"containing|matching|whose|not including|larger than|smaller than|bigger than|"
                 r"between|empty files?|hours?|hrs?|but keep|leave out|skip|that are|"
                 r"starting with|ending with|starts with|ends with|beyond|not (?:older|newer|modified|created)|"
                 r"at least|at most|more than|less than|over \d+|above \d+)\b|\d\s*(?:[kmgt]i?b|bytes?|b)\b|[<>]", remainder, re.I):
        raise ValueError("I couldn't apply every condition. Please simplify the filters or name the files.")
    return text.strip(), f

