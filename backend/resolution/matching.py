from __future__ import annotations

import difflib

FUZZY_CUTOFF = 0.75


def fuzzy_score(typed: str, other: str) -> float:
    """Similarity of two name_key()s from 0 to 1. Equal names score 1.0."""
    if not typed or not other:
        return 0.0
    if typed == other:
        return 1.0
    floor = 0.8 if len(typed) >= 4 and other.startswith(typed) else 0.0   # "repo" -> "reports"
    sm = difflib.SequenceMatcher(None, typed, other, autojunk=False)
    if sm.real_quick_ratio() < FUZZY_CUTOFF or sm.quick_ratio() < FUZZY_CUTOFF:
        return floor                                    # cheap upper bounds: skip the slow part
    return max(floor, sm.ratio())