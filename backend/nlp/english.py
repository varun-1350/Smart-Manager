"""Conservative English aliases. Never correct a path, payload or a destructive verb."""
import re

_READ_VERBS = ("find", "list", "show", "search", "open", "read", "count")

# Match complete leading phrases only. Keep arguments, quoted data and paths intact.
ALIASES = {
    "list": ("list out", "show me a list of", "give me a list of", "enumerate", "display all",
             "show me all", "browse", "print a list of"),
    "find": ("look for", "look up", "track down", "hunt down", "search for", "locate"),
    "create": ("set up", "generate", "build", "make", "add"),
    "append": ("tack on", "add the text", "append the text", "add text"),
    "delete": ("get rid of", "throw away", "throw out", "dispose of", "discard", "trash",
               "recycle", "erase", "remove"),
    "move": ("relocate", "transfer", "shift", "move over", "send over"),
    "copy": ("make a copy of", "make a duplicate of", "copy over"),
    "rename": ("change the name of", "retitle", "relabel"),
    "open": ("pull up", "launch", "open up"),
    "read": ("show the contents of", "read the contents of", "display the text of"),
    "count": ("tally", "count up"),
}
_VERB_MAP = {phrase: verb for verb, phrases in ALIASES.items() for phrase in phrases}
ALIAS_PATTERN = "|".join(re.escape(p).replace(r"\ ", r"\s+") for p in sorted(_VERB_MAP, key=len, reverse=True))
_LEADING = re.compile(
    rf"^(?:(?:could|would|can) you\s+)?(?:please\s+)?({ALIAS_PATTERN})\s+", re.I)


def normalize_action(text):
    match = _LEADING.match(text)
    if not match:
        return text
    phrase = " ".join(match[1].lower().split())
    verb = _VERB_MAP[phrase]
    args = text[match.end():]
    if verb == "create" and not re.match(
            r"(?:(?:a|an|the|new|another)\s+)*(?:folder|directory|(?:text )?file)\s+", args, re.I):
        return text  # add "hello" to notes.txt is an edit
    if verb == "append" and args[0] not in "\"'":
        return text
    if verb == "copy" and not re.search(r"\s+(?:to|into)\s+", args, re.I):
        return text
    if phrase in ("display all", "show me all", "browse") and not re.match(
            r"(?:files|folders|items|documents|pdfs|photos|images|videos)\b", args, re.I):
        return text
    return f"{verb} {args}"


def _one_edit(a, b):
    if len(a) == len(b):
        diffs = [i for i, c in enumerate(a) if c != b[i]]
        return (len(diffs) == 2 and diffs[1] == diffs[0] + 1
                and a[diffs[0]:diffs[1]+1][::-1] == b[diffs[0]:diffs[1]+1])
    longer, shorter = sorted((a, b), key=len, reverse=True)
    return len(longer) == len(shorter)+1 and any(
        longer[:i]+longer[i+1:] == shorter for i in range(len(longer)))


def normalize_clause(text):
    text = normalize_action(text)
    start = re.match(r"^(?:(?:please|can you|could you|would you)\s+)?([a-z]{3,7})\s+", text, re.I)
    if start:
        word = start[1].lower()
        if word not in ("now", "new", "last", "slow", "show", "how", "red", "and", "should", "can"):
            matches = [v for v in _READ_VERBS if _one_edit(word, v)]
            if len(matches) == 1:
                text = text[:start.start(1)] + matches[0] + text[start.end(1):]
    for pattern, replacement in (
        (r'^(copy (?:the )?(?:folder|directory) .+?) (?:including (?:all )?subfolders|recursively)$', r'\1'),
        (r'^(copy (?:the )?(?:folder|directory) .+?) (?:including (?:all )?subfolders|recursively) (to|into) ', r'\1 \2 '),
        (r'^copy (?:the )?(?:folder|directory) (.+?) (?:to|into) (.+)$', r'copy folder \1 to \2'),
        (r'^copy folder ([\w.-]+(?: [\w.-]+)+?) to (.+)$', r'copy folder "\1" to \2'),
        (r"^(?:show (?:me )?all files|list every file)\b", "list files"),
        (r"^number of\b", "how many"),
        (r"^(?:i want to )?see what (.+?) says[.?!]*$", r"read \1"),
        (r"^stick (.+?) in (.+)$", r"move \1 to \2"),
        (r"^(?:throw away|dispose of)\s+", "delete "),
        (r"^rename ([\w.-]+) into ", r"rename \1 to "),
        (r"^(append|add) (.+?) to the file i (?:just )?(?:created|opened|edited)$", r"\1 \2 to it"),
        (r"^list (.+?) including subfolders$", r"find \1 including subfolders"),
    ):
        text = re.sub(pattern, replacement, text, flags=re.I)
    # Keep a multiword filename together. Leave lists and qualified names to the parser.
    single = re.fullmatch(r"((?:(?:please|can you|could you) )?(?:copy|open|read) )"
                          r"([\w-]+(?: [\w-]+)+\.[a-z0-9]{1,8})(\s+(?:to|into|in|from) .+)?", text, re.I)
    if single and not re.search(r"\b(?:all|the|a|file|files|and|or|except|if|path|from|in|to|not|only|duplicate)\b",
                                single[2], re.I):
        text = f'{single[1]}"{single[2]}"{single[3] or ""}'
    return text


def file_copy(text, entities):
    """Only an explicit copy command with a destination can become a filesystem copy."""
    if not entities.destination or not re.match(
            r"^(?:(?:can|could|would) you\s+)?(?:please\s+)?copy\s+", text, re.I):
        return False
    return not re.search(r"\b(?:clipboard|(?:the )?(?:file )?(?:path|location|address) of)\b", text, re.I)

