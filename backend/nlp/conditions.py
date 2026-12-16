"""Bounded Boolean grammar for file metadata. No user-provided code or regex."""
import re
from pathlib import Path

from .constraints import _SIZE, _RANGE, _bytes

_TOKEN = re.compile(r'''(?:"[^"]+"|'[^']+'|[()]|\b(?:and|or|not)\b|[^()'"\s]+)''', re.I)


def _atom(text):
    text = re.sub(r"^(?:they are|it is|the file is|file is|its size is|size is|size)\s+", "", text, flags=re.I)
    if text.lower() == "not empty":
        return lambda name, st, now: st.st_size != 0
    if text.lower() == "empty":
        return lambda name, st, now: st.st_size == 0
    m = _SIZE.fullmatch(text)
    if m:
        op, n = (m[1] or m[2]).lower(), _bytes(m[3], m[4])
        if op in ("equal to", "exactly"):
            return lambda name, st, now: st.st_size == n
        if op in ("larger than", "bigger than", "more than", "above", "over", ">"):
            return lambda name, st, now: st.st_size > n
        if op in ("at least", "no less than", ">="):
            return lambda name, st, now: st.st_size >= n
        if op in ("at most", "no more than", "<="):
            return lambda name, st, now: st.st_size <= n
        return lambda name, st, now: st.st_size < n
    m = _RANGE.fullmatch(text)
    if m:
        lo, hi = _bytes(m[1], m[2]), _bytes(m[3], m[4])
        if hi < lo:
            raise ValueError("The upper size must be at least the lower size.")
        return lambda name, st, now: lo <= st.st_size <= hi
    m = re.fullmatch(r"(?:modified )?(older than|newer than|in the last|within the last) (\d{1,5}) (hours?|days?|weeks?)", text, re.I)
    if m:
        age = int(m[2]) * {"h":3600,"d":86400,"w":604800}[m[3][0].lower()]
        if m[1].lower() == "older than":
            return lambda name, st, now: now - st.st_mtime > age
        return lambda name, st, now: 0 <= now - st.st_mtime < age
    m = re.fullmatch(r'''(?:the |its )?(?:file ?name|name|extension) (contains|starts with|ends with|is) ("[^"]+"|'[^']+'|[\w.-]+)''', text, re.I)
    if m:
        op, value = m[1].lower(), m[2].strip("\"'").casefold()
        extension = text.lower().split(" "+op+" ")[0].endswith("extension")
        def matches(name, st, now):
            actual = name.casefold()
            if extension:
                actual = Path(actual).suffix.lstrip(".")
            wanted = value.lstrip(".") if extension else value
            return {"is": actual == wanted, "contains": wanted in actual,
                    "starts with": actual.startswith(wanted), "ends with": actual.endswith(wanted)}[op]
        return matches
    raise ValueError(f"I couldn't apply “{text}”. Use size, modified age, filename or extension.")


def compile_condition(expression):
    if not isinstance(expression, str) or not expression or len(expression) > 600:
        raise ValueError("Give a condition up to 600 characters.")
    matches = list(_TOKEN.finditer(expression))
    if len(matches) > 100 or any(expression[a:b].strip() for a,b in zip(
            [0]+[m.end() for m in matches], [m.start() for m in matches]+[len(expression)])):
        raise ValueError("Check the quotes and length of the condition.")
    tokens = [m[0] for m in matches]
    pos = 0

    def peek():
        return tokens[pos].lower() if pos < len(tokens) else ""

    def primary():
        nonlocal pos
        if peek() == "not":
            pos += 1
            child = primary()
            return lambda *args: not child(*args)
        if peek() == "(":
            pos += 1
            child = expression_or()
            if peek() != ")":
                raise ValueError("Missing closing parenthesis.")
            pos += 1
            return child
        start = pos
        between = False
        while peek() and peek() not in ("(", ")", "or"):
            if peek() == "and":
                if not between:
                    break
                between = False
            elif peek() == "between":
                between = True
            pos += 1
        if start == pos:
            raise ValueError("A condition is missing.")
        return _atom(" ".join(tokens[start:pos]))

    def conjunction():
        nonlocal pos
        items = [primary()]
        while peek() == "and":
            pos += 1
            items.append(primary())
        return lambda *args: all(fn(*args) for fn in items)

    def expression_or():
        nonlocal pos
        items = [conjunction()]
        while peek() == "or":
            pos += 1
            items.append(conjunction())
        return lambda *args: any(fn(*args) for fn in items)

    test = expression_or()
    if pos != len(tokens):
        raise ValueError("Check the parentheses and logical operators.")
    return test

