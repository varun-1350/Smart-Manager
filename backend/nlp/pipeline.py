from __future__ import annotations

import re

from .confidence import is_confident, Confidence
from .file_commands import file_command
from .english import ALIAS_PATTERN, normalize_action, normalize_clause, file_copy
from .constraints import extract_constraints, help_request
from .entity_extractor import blank_quoted, extract_entities, mask_entities, quoted_spans
from .intent_classifier import IntentClassifier
from .intents import MUTATING_INTENTS, TRIGGER_HINT, UNSUPPORTED, has_trigger
from .negation import find_negated_actions, negated_intents
from .result import ClauseResult, Entities, NLPResult, NLPStatus

_VERBS = (rf"(?:{ALIAS_PATTERN}|find|search|locate|list|show|open|launch|create|make|move|relocate|"
          r"transfer|shift|put|place|drop|stash|stick|delete|remove|trash|erase|discard|"
          r"dispose|throw|get\s+rid|copy|rename|add|append|write|insert|edit|replace|"
          r"count|sort|read|give|display|tell|how\s+(?:many|much|big|large)|"
          r"what\s+(?:is|are|was))")

# "delete the last line of x.txt" edits INSIDE a file; it must never become a file delete
_PARTIAL_DELETE = re.compile(
    r"\b(?:lines?|words?|paragraphs?|sentences?|contents?)\b", re.IGNORECASE)

# Split on  ; , and / then / after that  ONLY if an action verb follows.
_SPLIT = re.compile(
    r"\s*(?:[;,]|\band\b|\bthen\b|\bafter\s+that\b)"
    r"(?:\s*(?:[;,]|\band\b|\bthen\b))*"
    rf"\s+(?={_VERBS}\b(?!\.[A-Za-z0-9]))",      # "and Copy.txt" is a file name, not an action
    re.IGNORECASE,
)
# "rename a.txt to b.txt in"  ->  a trailing preposition is a typo, not a request
_DANGLING = re.compile(r"(?:\s+(?:in|to|into|from|on|at|of|and|then))+\s*[.!?]*\s*$",
                       re.IGNORECASE)

_NEEDS_TARGET = {"OPEN", "MOVE", "COPY_FILE", "DELETE", "RENAME",
                 "COPY_TO_CLIPBOARD", "COPY_PATH_TO_CLIPBOARD"}


def normalize_text(text: str) -> str:
    for old, new in (("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'), ("\u201d", '"')):
        text = text.replace(old, new)
    if re.search(r"\s(?:if|where)\b", text, re.I):
        return text.strip()
    return _DANGLING.sub("", text.strip()).strip()


def split_clauses(text: str) -> list[str]:
    spans = quoted_spans(text)          # never split inside 'quoted text'
    parts, last = [], 0
    for m in _SPLIT.finditer(text):
        if any(s <= m.start() < e for s, e in spans):
            continue
        parts.append(text[last:m.start()])
        last = m.end()
    parts.append(text[last:])
    return [p.strip() for p in parts if p.strip()]

def _missing(intent: str, e: Entities, has_previous: bool, has_subject: bool = False) -> list[str]:
    target = e.has_target(has_previous, has_subject)
    missing = []
    # "all PDFs in Downloads", "files older than 30 days", "the newest file in Downloads"
    # describe WHICH files in words; the planner turns them into a search.
    selector = bool(e.file_types or e.dates or e.item_kind or (e.sort_by and e.locations))
    if intent in _NEEDS_TARGET and not (target or selector):
        missing.append("which file or folder")
    if intent == "READ_TEXT_FILE" and not target:
        missing.append("which text file")
    if intent == "FILE_INFO" and not (target or e.locations or e.answer):
        missing.append("which file or folder")
    if intent == "SEARCH" and not (target or e.dates or e.item_kind or e.recent
                                   or e.order or e.limit):
        missing.append("what to search for")
    if intent in ("MOVE", "COPY_FILE") and not e.destination:
        missing.append("the destination folder")
    if intent == "RENAME" and not e.new_name:
        missing.append("the new name")
    if intent == "CREATE_FOLDER" and not (e.names or e.paths or e.texts):
        missing.append("the folder name")
    if intent == "CREATE_TEXT_FILE" and not (e.filenames or e.names or e.paths or e.texts):
        missing.append("the file name")
    if intent == "EDIT_TEXT_FILE":
        if not (e.filenames or e.paths or e.relpaths or e.names
                or ((has_previous or has_subject) and e.references)):
            missing.append("which text file")
        if e.edit_op is None:
            missing.append("what change to make (add or replace text)")
        elif e.edit_op == "append" and len(e.texts) != 1:
            missing.append("exactly one piece of text to add")
        elif e.edit_op == "replace" and len(e.texts) != 2:
            missing.append("the old text and the new text, each in quotes")
    return missing   # LIST needs nothing
def _analyze_clause(clause: str, clf: IntentClassifier, has_previous: bool,
                    has_subject: bool = False) -> ClauseResult:
    clause = normalize_clause(clause)
    try:
        clean, filters = extract_constraints(clause)
    except ValueError as exc:
        return ClauseResult(clause, NLPStatus.NEEDS_CLARIFICATION, None, 0, 0, Entities(),
                            reason=str(exc))
    entities = extract_entities(clean)
    entities.filters = filters
    if filters.active() and not (entities.file_types or entities.item_kind or entities.filenames):
        entities.item_kind = "file"
    negated_verbs = sorted(find_negated_actions(clause))
    blocked = negated_intents(clause)
    if file_copy(clean, entities):
        if not re.search(r"""\b(?:to|into)\s+(?:(?:the|my)\s+)?(?:folder\s+)?(?:"[^"]+"|'[^']+'|[^\s"']+)\s*[.!?]*$""",
                         clean, re.I):
            return ClauseResult(clause, NLPStatus.NEEDS_CLARIFICATION, None, 0, 0, entities,
                                reason="Please put the destination folder at the end and quote names with spaces.")
        conf = Confidence("COPY_FILE", 1.0, None, 1.0)
    elif filters.duplicates and re.match(r"^(?:delete|remove)\b", clean, re.I):
        conf = Confidence("DELETE", 1.0, None, 1.0)
    else:
        conf = clf.predict(clean)
        if not is_confident(conf) and entities.dates and re.match(r"^move\b", clean, re.I):
            simple = clean
            for phrase in entities.dates:
                simple = simple.replace(phrase, "")
            candidate = clf.predict(" ".join(simple.split()))
            if candidate.top_intent == "MOVE":
                conf = candidate
    if conf.top_intent == "CREATE_FOLDER":
        match = re.search(r"\b(?:named|called)\s+([\w.-]+(?:[ \t]+[\w.-]+)*?)(?=\s+(?:in|inside|under|on)\s+|[!?]*$)",
                          blank_quoted(clean), re.I)
        if match and " " in match[1] and not entities.texts and not entities.paths:
            name = match[1].rstrip(".")
            if re.search(r"\b(?:and|then|or|with|to|in|inside|under|on)\b", name, re.I):
                return ClauseResult(clause, NLPStatus.NEEDS_CLARIFICATION, None, 0, 0, entities,
                                    reason="Please put the folder name in double quotes.")
            entities = extract_entities(clean[:match.start(1)] + '"' + name + '"' + clean[match.end(1):])
            entities.filters = filters

    def make(status: NLPStatus, reason: str = "") -> ClauseResult:
        return ClauseResult(
            text=clause, status=status, intent=conf.top_intent,
            confidence=round(conf.top_prob, 3), margin=round(conf.margin, 3),
            entities=entities, negated_actions=negated_verbs, reason=reason,
        )

    if entities.deep and filters.shallow:
        return make(NLPStatus.NEEDS_CLARIFICATION, "Should I include subfolders?")
    # 1. not sure -> ask
    if not is_confident(conf):
        return make(NLPStatus.NEEDS_CLARIFICATION,
                    f'I\'m not sure what you want me to do with: "{clause}". Could you rephrase?')
    # 2. confidently out of scope
    if conf.top_intent == "READ_TEXT_FILE" and re.search(r"\b(?:aloud|out loud)\s*[.!?]*$", blank_quoted(clause), re.I):
        return make(NLPStatus.UNSUPPORTED, "Reading aloud is not supported. I can display text instead.")
    if conf.top_intent == UNSUPPORTED:
        return make(NLPStatus.UNSUPPORTED, "That request isn't supported yet.")
    # 3. negation: block the negated intent, and ANY file-changing intent
    if blocked and (conf.top_intent in blocked or conf.top_intent in MUTATING_INTENTS):
        return make(NLPStatus.NEEDS_CLARIFICATION,
                    f"You said not to {', '.join(negated_verbs)}. I won't act until you "
                    "tell me exactly what you want.")
    # 3b. partial delete is editing inside a file, never deleting it
    if conf.top_intent == "DELETE" and _PARTIAL_DELETE.search(blank_quoted(clause)):
        return make(NLPStatus.NEEDS_CLARIFICATION,
                    "That sounds like removing text inside a file. I can only add or "
                    "replace text, and I won't delete the file itself unless you ask.")
    # 3c. a file-changing intent must be backed by a word that really means it
    if not has_trigger(conf.top_intent, mask_entities(clause)):
        hint = TRIGGER_HINT[conf.top_intent]
        return make(NLPStatus.NEEDS_CLARIFICATION,
                    f"I'm not sure you want me to {hint} anything. If you do, please say "
                    f"it with the word '{hint}'.")
    # 4. required details missing -> ask
    missing = _missing(conf.top_intent, entities, has_previous, has_subject)
    if missing:
        return make(NLPStatus.NEEDS_CLARIFICATION, "I need " + " and ".join(missing) + ".")
    return make(NLPStatus.OK)


def analyze(text: str, classifier: IntentClassifier, has_subject: bool = False,
            has_results: bool = False) -> NLPResult:
    """has_subject: the conversation remembers a file, so 'it' / 'that file' can mean it."""
    text = normalize_text(text)
    edit = re.fullmatch(r"(?:i want to |please )?edit\s+([\w.-]+\.(?:txt|md|csv|log))", text, re.I)
    if edit:
        status = NLPStatus.NEEDS_CLARIFICATION
        reason = (f'What should I change in {edit[1]}? Try append "new text" to {edit[1]} '
                  f'or replace "old" with "new" in {edit[1]}.')
        return NLPResult(text, status, [ClauseResult(text, status, "EDIT_TEXT_FILE", 0, 0,
                                                   extract_entities(text), reason=reason)])
    if help_request(text):
        status = NLPStatus.NEEDS_CLARIFICATION
        examples = {"unzip": "unzip photos.zip to Restored", "extract": "extract photos.zip to Restored",
                    "decompress": "unzip photos.zip to Restored", "unpack": "unpack photos.zip to Restored",
                    "zip": "zip folder Photos as photos.zip", "compress": "compress folder Photos into a ZIP",
                    "properties": "show properties of notes.txt", "sizes": "list files and folders with sizes",
                    "delete": "delete notes.txt", "rename": "rename notes.txt to journal.txt",
                    "move": "move notes.txt to Archive", "create": 'create a folder named "Project Alpha"'}
        example = next((v for k, v in examples.items() if k in text.lower()), "list files in Downloads")
        message = (f"I haven't run anything. An example command is “{example}”. "
                   "Review the file paths before approving a change. Creation can run immediately.")
        return NLPResult(text, status, [ClauseResult(text, status, None, 0, 0, Entities(), reason=message)])
    text = re.sub(r"^now\s+(?=show|sort|open|list|find)", "", text, flags=re.I)
    special = file_command(text)
    if special:
        return special
    text = normalize_action(text)
    if re.fullmatch(r"undo(?: that| it| last action)?[.!?]*", text, re.I):
        status = NLPStatus.NEEDS_CLARIFICATION
        return NLPResult(text, status, [ClauseResult(text, status, None, 0, 0, Entities(),
                          reason="Use Undo on the latest reversible change to review and confirm it.")])
    text = re.sub(r"^show (?:me )?(?:the )?(?=(?:\w+ )?(?:newest|oldest|largest|biggest|smallest) files\b)",
                  "list the ", text, flags=re.I)
    text = re.sub(r"^(?:show (?:me )?|what is )(?:the )?(?=(?:\w+ )?(?:newest|oldest|largest|biggest|smallest)\b)",
                  "find the ", text, flags=re.I)
    text = re.sub(r"^(show|find) every file\b", r"\1 files", text, flags=re.I)
    text = re.sub(r"^recent (?=pdfs|images|files|photos|videos|documents)", "find recently modified ", text, flags=re.I)
    if re.fullmatch(r"(?:pdfs|images|photos|videos|documents)(?: in [\w.-]+)?[!?]?", text, re.I):
        text = "find " + text
    text = re.sub(r"^(delete|move|open) only the (oldest|newest|smallest|largest) ", r"\1 the \2 ", text, flags=re.I)
    created = re.fullmatch(r'(create a folder named ([\w.-]+(?: [\w.-]+)*?)) then move ([\w.-]+) into it', text, re.I)
    if created:
        text = f'{created[1]} then move {created[3]} to "{created[2]}"'
    ordinal = re.fullmatch(r"open (?:the )?(first|second|third|fourth|fifth)(?: one| file)?[.!?]*", text, re.I)
    if ordinal:
        text = "open it"
    follow = ordinal or re.fullmatch(r"(?:(?:open|find) (?:the )?(?:largest|smallest|newest|oldest|biggest)(?: one)?|"
                          r"(?:move|copy) (?:them|those|these) (?:to|into) [\w.-]+|"
                          r"sort (?:them|those|these) by (?:size|date|name)(?: ascending| descending)?|"
                          r"show only (?:the )?(?:pdfs|images|photos|videos|documents))[\s.!?]*", text, re.I)
    if re.fullmatch(r"show (?:only )?(?:the )?(?:large|small|big|old|new) ones[.!?]*", text, re.I):
        status = NLPStatus.NEEDS_CLARIFICATION
        return NLPResult(text, status, [ClauseResult(text, status, None, 0, 0, Entities(),
                          reason="Which size or date limit should I use? Please include a number and unit.")])
    if follow and not has_results and not re.match(r"find ", text, re.I):
        status = NLPStatus.NEEDS_CLARIFICATION
        return NLPResult(text, status, [ClauseResult(text, status, None, 0, 0, Entities(),
                          reason="Please list the files first so I know which results you mean.")])
    if follow and has_results:
        text = re.sub(r"^show only (?:the )?", "list ", text, flags=re.I)
    clauses = [
        _analyze_clause(c, classifier, has_previous=i > 0 or bool(follow and has_results), has_subject=has_subject)
        for i, c in enumerate(split_clauses(text))
    ]
    if follow and has_results and clauses:
        clauses[0].entities.previous = True
        if ordinal:
            clauses[0].entities.position = ("first", "second", "third", "fourth", "fifth").index(ordinal[1].lower()) + 1
    if not clauses:
        status = NLPStatus.NEEDS_CLARIFICATION
    elif any(c.status == NLPStatus.UNSUPPORTED for c in clauses):
        status = NLPStatus.UNSUPPORTED
    elif any(c.status == NLPStatus.NEEDS_CLARIFICATION for c in clauses):
        status = NLPStatus.NEEDS_CLARIFICATION
    else:
        status = NLPStatus.OK
    return NLPResult(original=text, status=status, clauses=clauses)
