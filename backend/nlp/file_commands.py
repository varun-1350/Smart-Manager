"""Standalone English requests with explicit arguments. Quoted names stay literal."""
import re
from .result import ClauseResult, Entities, NLPResult, NLPStatus

_NAME = r"""(?:"[^"]+"|'[^']+'|[^\s"'?!,;]+)"""
_MULTI = rf"(?:{_NAME}|[\w.-]+(?: (?!and |then |as |into |in |to |if |where |or )[\w.-]+)+)"
_ARCHIVE = re.compile(
    r"^(zip(?: up)?|compress|pack|archive|make a zip of|create a zip(?: file)? (?:of|from)|"
    r"extract(?: all files from)?|unzip|unpack|decompress)\s+"
    r"(?:the )?(?:(?:folder|directory|file|archive|zip file) )?"
    rf"({_MULTI})(?:\s+(?:as|to|into|in)\s+(.+))?$", re.I)
_INFO = re.compile(
    r"(?:(?:list|show|display|give|tell|get|view|what are|what is)(?: me)? (?:all )?(?:the )?)?"
    r"(?:file )?(?:info(?:rmation)?|details|properties|metadata|stats|attributes)"
    rf"(?: about| of| for| on)? (?:the )?(?:file )?({_MULTI})(?: in ({_MULTI}))?", re.I)
_SIZES = re.compile(
    r"(?:list|show|display|enumerate|browse)(?: me)? (?:all )?(?:the )?"
    r"(files?(?: (?:and|&) (?:folders?|directories|directory))?|folders?(?: (?:and|&) files?)?|items|contents|everything)"
    rf"(?: (?:in|of|inside|under) (?:the )?(?:(?:folder|directory) )?({_NAME}))?"
    r"(?: (?:with|including|along with|and) (?:(?:their|there|each|its) )?(?:file )?(sizes?)"
    rf"(?: (?:in|of|inside) ({_NAME}))?)?", re.I)


def literal(name):
    return name[1:-1] if name[0] in "\"'" else name


def target(name):
    if re.match(r"^[a-z]:[\\/]", name, re.I):
        return Entities(paths=[name])
    if "\\" in name or "/" in name:
        return Entities(relpaths=[name])
    return Entities(names=[name])


def file_command(text):
    command = re.sub(r"^(?:(?:can|could|would) you )?(?:please )?", "", text, flags=re.I).rstrip(".?!")

    def result(intent, entities, reason=""):
        status = NLPStatus.NEEDS_CLARIFICATION if reason else NLPStatus.OK
        return NLPResult(text, status, [ClauseResult(text, status, intent, 1., 1., entities, reason=reason)])

    m = _INFO.fullmatch(command)
    if m and m[1].lower() not in ("it", "them", "files", "folders"):
        entities = target(literal(m[1]))
        if m[2]:
            entities.locations = [literal(m[2])]
        return result("FILE_INFO", entities)
    m = _SIZES.fullmatch(command)
    if m and (m[3] or " " in m[1]) and not (m[2] and m[4]):
        kind = {"file": "file", "files": "file", "folder": "folder", "folders": "folder"}.get(m[1].lower())
        folder = m[2] or m[4]
        return result("LIST", Entities(details=True, item_kind=kind,
                                       locations=[literal(folder)] if folder else []))
    m = _ARCHIVE.fullmatch(command)
    if not m:
        if re.match(r"^(?:zip|compress|unzip|decompress|extract|unpack|pack|archive|(?:make|create) a zip)\s", command, re.I):
            return result(None, Entities(), 'Name one file or folder. Quote names with spaces, e.g. zip "Family Photos".')
        return None
    verb, source, output = m.groups()
    extract = verb.lower().startswith(("extract", "unzip", "unpack", "decompress"))
    entities = target(literal(source))
    if extract and not literal(source).lower().endswith(".zip"):
        return result(None, entities, "Please name a .zip file to extract.")
    if output and not extract and re.fullmatch(r"(?:a )?zip(?: file| archive)?", output, re.I):
        output = None
    if output:
        if not re.fullmatch(_MULTI, output) or (not extract and not literal(output).lower().endswith(".zip")):
            return result(None, entities, "Use a single destination folder for extraction or a filename ending in .zip for compression.")
        entities.destination = literal(output)
    return result("EXTRACT_ZIP" if extract else "CREATE_ZIP", entities)
