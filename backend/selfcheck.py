"""Checks that a build (or a development setup) has everything it needs.

    python -m backend.selfcheck --sandbox D:\\SmartManagerTest

It reads and lists inside the sandbox and sends ONE throw-away file to the Recycle Bin (to prove
that part of the package works). Nothing else is changed.
"""
from __future__ import annotations

import argparse
import importlib
import secrets
import uuid
from pathlib import Path

from backend.api.app import create_app
from backend.appdirs import data_dir, resource_dir
from backend.nlp.intent_classifier import IntentClassifier
from backend.serve import build_assistant
from backend.tools.filesystem import files

LIBRARIES = ("sklearn", "joblib", "fastapi", "uvicorn", "webview", "send2trash")


def run_self_check(sandbox, *, build=None, load_model=None, trash=None) -> int:
    build = build or build_assistant
    load_model = load_model or IntentClassifier.load
    sandbox = Path(sandbox)
    failures: list[str] = []
    state: dict = {}

    def check(name, fn):
        try:
            detail = fn()
        except Exception as exc:
            failures.append(name)
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
        else:
            print(f"ok   {name}" + (f": {detail}" if detail else ""))

    def interface():
        index = resource_dir() / "frontend" / "dist" / "index.html"
        if not index.is_file() or index.stat().st_size == 0:
            raise FileNotFoundError(f"missing {index}")
        return str(index.parent)

    def data_folder():
        folder = data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".selfcheck-{uuid.uuid4().hex[:8]}"
        probe.write_text("ok", encoding="utf-8")
        same = probe.read_text(encoding="utf-8") == "ok"
        probe.unlink()
        if not same:
            raise OSError("what was written doesn't match what was read")
        return str(folder)

    def libraries():
        for name in LIBRARIES:
            importlib.import_module(name)
        return ", ".join(LIBRARIES)

    def model():
        conf = load_model().predict("list files")
        if not conf.top_intent:
            raise ValueError("the model gave no answer")
        return f"'list files' -> {conf.top_intent} ({conf.top_prob:.2f})"

    def assistant():
        built, cfg = build(str(sandbox), False)
        state["assistant"] = built
        return f"{len(cfg.allowed_roots)} allowed folder(s)"

    def request():
        if "assistant" not in state:
            raise RuntimeError("skipped: the assistant didn't start")
        turn = state["assistant"].handle("list files")
        if turn.kind != "executed":
            raise RuntimeError(f"got '{turn.kind}': {turn.message}")
        return "answered 'list files'"

    def recycle():
        if not sandbox.is_dir():
            raise FileNotFoundError(f"the sandbox folder doesn't exist: {sandbox}")
        probe = sandbox / f"smart_manager_selfcheck_{uuid.uuid4().hex[:8]}.txt"
        probe.write_text("self-check", encoding="utf-8")
        files.move_to_recycle_bin(probe, trash=trash)
        return "a throw-away file was sent to the Recycle Bin (you can empty it from there)"

    def server():
        if "assistant" not in state:
            raise RuntimeError("skipped: the assistant didn't start")
        create_app(state["assistant"], secrets.token_urlsafe(32))
        return "created"

    print("Smart Manager self-check")
    check("user interface files", interface)
    check("data folder", data_folder)
    check("libraries", libraries)
    check("intent model", model)
    check("assistant and security", assistant)
    check("answering a request", request)
    check("recycle bin", recycle)
    check("local server", server)
    if failures:
        print(f"SELF-CHECK FAILED: {', '.join(failures)}")
        return 1
    print("SELF-CHECK PASSED")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Smart Manager self-check")
    parser.add_argument("--self-check", action="store_true")      # accepted, so the exe can pass it
    parser.add_argument("--sandbox", required=True)
    args = parser.parse_args()
    return run_self_check(args.sandbox)


if __name__ == "__main__":
    raise SystemExit(main())