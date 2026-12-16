"""Run python -m scripts.check_nlp_plans from the repository root. Executes no plans."""

import json
from collections import Counter
from datetime import date

from backend.nlp.intent_classifier import IntentClassifier
from backend.nlp.intents import UNSUPPORTED
from backend.nlp.pipeline import analyze
from backend.nlp.result import NLPStatus
from backend.nlp.training.evaluate import _same
from backend.nlp.training.train import EVAL_PATH, verify_corpus
from backend.planner.builder import build_plan


PROBES = (
    "list all files in Archive",
    "show every file in Archive",
    "show me the five newest PDFs",
    "find the five newest PDFs",
    "find PDFs then open the largest",
    "open it",
    "don't delete notes.txt",
    "read notes.txt aloud",
    "find PDFs larger than 10 MB",
    "list everything except images",
    "move all PDFs in Downloads except invoices to Archive",
    "delete PDFs smaller than 1 MB in Downloads",
)


def main():
    verify_corpus()
    rows = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    model = IntentClassifier.load()
    for subject in (True, False):
        counts = Counter()
        for row in rows:
            result = analyze(row["text"], model, has_subject=subject)
            if len(result.clauses) != 1:
                counts["unscored"] += 1
            elif result.status != NLPStatus.OK:
                counts["refused" if row["intent"] == UNSUPPORTED else "asked"] += 1
            elif _same(result.clauses[0].intent, row["intent"]):
                counts["correct"] += 1
            else:
                counts["wrong"] += 1
        print(f"has_subject={subject}", counts)
    for text in PROBES:
        result = analyze(text, model, has_subject=False)
        print(text, result.status.value)
        if result.status == NLPStatus.OK:
            plan = build_plan(result, today=date(2026, 12, 16))
            for task in plan.tasks:
                print("  ", task.action, task.parameters)


if __name__ == "__main__":
    main()
