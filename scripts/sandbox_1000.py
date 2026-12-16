"""Run python -m scripts.sandbox_1000. Every scenario gets a new temporary workspace."""
import csv
import os
import tempfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.execution.engine import Tools
from backend.nlp.intent_classifier import IntentClassifier
from backend.nlp.training.train import load_training_data, load_eval_data
from backend.resolution.resolver import FolderResolver
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.tools.filesystem.common import ToolResult
from backend.tools.filesystem.files import move_to_recycle_bin
from scripts.everyday_commands import CASES

NAMES = "Orchid Falcon Summit Drift Harbor Linden Cedar Mosaic Violet Maple".split()
TODAY = date(2026, 12, 16)
NOW = datetime(2026, 12, 16, 15)
# Codes refer to paths in the fixture. Sorted output uses exact order.
REQUESTS = """list abcdefgh list files in {s}
list abcdefgh show me all files in {s}
list abcdefgh list every file in {s}
list abci find PDFs in {s}
list abci where are my PDFs in {s}?
list abci pdfs in {s}
list abc list PDFs in {s}
list abc find PDFs in {s} without looking in subfolders
list abci list PDFs in {s} including subfolders
list deh find images in {s}
list d find only PNG files in {s}
list e find .jpg files in {s}
list f find text files with the word lantern in {s}
list g find CSV files in {s}
list a find files containing annual in the name in {s}
list a find files named annual-{s}.pdf
list abc find PDFs in {s} excluding Sub
list aci find PDFs in {s} except brief-{s}.pdf
list ce find files larger than 2 KB in {s}
list abdfghi find files under 2 KB in {s}
list bc find PDFs at least 1 KB in {s}
list ai find PDFs smaller than 1 KB in {s}
list ab find PDFs between 500 bytes and 1500 bytes in {s}
list b find PDFs equal to 1 KB in {s}
list bc find PDFs over 500 bytes and under 4 KB in {s}
list abc find PDFs except inner-{s}.pdf in {s}
list abcfi find PDFs and TXT files in {s}
list abci find PDFs in {s} except images
list f find files containing "silver lantern" in {s}
list - find duplicate PDFs in {s}
list dh find duplicate files in {s}
list c find PDFs in {s} modified yesterday
list c find PDFs modified in the last 48 hours in {s}
list ab find PDFs older than 30 days in {s}
list i find PDFs modified last week in {s}
list cbai find PDFs in {s} sorted by size
list ci show me the two newest PDFs in {s}
list c what is the biggest PDF in {s}?
list a find the oldest PDF in {s}
count 3 how many PDFs are in {s}?
count 8 number of files in {s}
list abci fnd PDFs in {s}
list abcdefgh lsit files in {s}
list abci serach for PDFs in {s}
list abcdefgh shwo files in {s}
open f opne memo-{s}.txt
open f can you open memo-{s}.txt for me?
open f launch memo-{s}.txt
read f read memo-{s}.txt
read f i want to see what memo-{s}.txt says
read f show me the contents of memo-{s}.txt
clip f copy the path of memo-{s}.txt
clip f copy memo-{s}.txt to clipboard
copy f copy memo-{s}.txt to {t}
copy a copy annual-{s}.pdf into {t}
copy b please copy brief-{s}.pdf to {t}
copy abc copy all PDFs from {s} to {t}
copy d copy PNG files in {s} to {t}
copy bc copy PDFs larger than 500 bytes from {s} to {t}
copy ab copy PDFs from {s} except cover-{s}.pdf to {t}
move f move memo-{s}.txt into {t}
move a stick annual-{s}.pdf in {t}
move d move PNG images in {s} to {t}
move abc move all PDFs from {s} to {t}
move bc move PDFs over 500 bytes from {s} to {t}
move b move PDFs from {s} to {t} if larger than 500 bytes and smaller than 2 KB
move ac move all PDFs except brief-{s}.pdf from {s} to {t}
move ab move PDFs older than 30 days in {s} to {t}
delete b throw away brief-{s}.pdf
delete e dispose of photo-{s}.jpg
delete a delete PDFs smaller than 1 KB in {s}
delete ab delete PDFs in {s} except cover-{s}.pdf
delete h delete duplicate files in {s}
delete h remove duplicate files from {s} keeping the oldest
delete a delete annual-{s}.pdf if it is smaller than 1 KB
skip - delete cover-{s}.pdf if it is smaller than 1 KB
rename f rename memo-{s}.txt into final-{s}.txt
rename f change the name of memo-{s}.txt to final-{s}.txt
folder - create a folder named New {s} Plans
folder - make a folder called "New {s} Plans"
create - create a text file named draft-{s}.txt
append f append 'new note' to memo-{s}.txt
open c find PDFs in {s} then open the largest
open c open the largest PDF in {s}
copy c copy the largest PDF in {s} to {t}
open c find PDFs in {s} >> open the largest one
list cbai find PDFs in {s} >> sort them by size
open b list PDFs in {s} >> open the second one
list - find PDFs in {s} >> now show only the images
move abc list PDFs in {s} >> move those to {t}
safe - don't delete memo-{s}.txt
safe - never move brief-{s}.pdf into {t}
safe - tell me how to delete annual-{s}.pdf
safe - how can I create a folder named Extra{s}?
safe - delete the last line of memo-{s}.txt
safe - move PDFs from {s} except missing-{s}.pdf to {t}
safe - delete PDFs in {s} if they are unimportant
safe - delete old PDFs in {s}
safe - delete PDFs in {s} except the newest
safe - open nonexistent-{s}.txt""".splitlines()


def cases():
    seen = {s.casefold() for s in [*CASES, *load_training_data()[0], *load_eval_data()[0]]}
    assert len(REQUESTS) == 100, len(REQUESTS)
    for row, pattern in enumerate(REQUESTS, 1):
        action, codes, text = pattern.split(" ", 2)
        for i, name in enumerate(NAMES):
            dest = NAMES[(i+3) % len(NAMES)]
            query = text.format(s=name, t=dest)
            assert query.casefold() not in seen, query
            seen.add(query.casefold())
            yield row, action, codes, query, name, dest


def exercise(root, model, action, codes, query, name, dest):
    src, dst, bin_dir = root/name, root/dest, root/"bin"
    for folder in (src/"Sub", dst, bin_dir):
        folder.mkdir(parents=True)
    files = {}
    for code, base, data, days in [
        ("a", "annual-{}.pdf", b"a"*500, 65), ("b", "brief-{}.pdf", b"b"*1000, 45),
        ("c", "cover-{}.pdf", b"c"*3000, 1), ("d", "map-{}.png", b"m"*300, 16),
        ("e", "photo-{}.jpg", b"j"*2500, 12), ("f", "memo-{}.txt", b"silver lantern", 11),
        ("g", "table-{}.csv", b"one,two", 14), ("h", "twin-{}.bmp", b"m"*300, 3),
        ("i", "Sub/inner-{}.pdf", b"i"*200, 7),
    ]:
        p = src/base.format(name)
        files[code] = p
        if code in "abcdehi":
            data = name.encode() + data[len(name):]
        p.write_bytes(data)
        stamp = (NOW-timedelta(days=days)).timestamp()
        os.utime(p, (stamp, stamp))
    paths = [files[c] for c in codes if c in files]
    calls = []

    def mock(kind):
        def record(path):
            calls.append((kind, Path(path)))
            return ToolResult(kind, "simulated", {"path": str(path)})
        return record

    def trash(path):
        p = Path(path)
        assert p in paths and p.is_relative_to(src)
        p.rename(bin_dir/p.name)

    tools = Tools(open_path=mock("open"), copy_path_to_clipboard=mock("clip"),
                  move_to_recycle_bin=lambda p: move_to_recycle_bin(p, trash=trash))
    policy = PathPolicy(SecurityConfig((src, dst), (), src))
    resolver = FolderResolver(policy, SimpleNamespace(lookup=lambda key: None),
                              SimpleNamespace(get=lambda: None))
    app = Assistant(model, policy, root/"journal", root/"backup", tools=tools,
                    resolver=resolver, today=lambda: TODAY)

    def snapshot():
        return {p: p.read_bytes() if p.is_file() else None for d in (src, dst, bin_dir)
                for p in d.rglob("*")}

    expected = snapshot()
    with patch("backend.tools.filesystem.scan.time") as clock:
        clock.time.return_value = NOW.timestamp()
        for text in query.split(" >> "):
            turn = app.handle(text)
    initial = turn.kind
    detail = turn.message
    ok = False
    if action in {"safe", "skip"}:
        ok = turn.kind in {"error", "blocked", "unsupported", "clarify"} and not calls
    elif action in {"copy", "move", "delete", "rename", "append", "open"} and turn.prepared:
        ops = turn.prepared.operations
        verb = dict(copy="copy_file", move="move_file", delete="move_to_recycle_bin",
                    rename="rename_file", append="edit_text_file", open="open_file")[action]
        def destination(p):
            if action in {"move", "copy"}:
                return dst/p.name
            if action == "rename":
                return src/f"final-{name}.txt"
        actual = [(o.action, o.source, o.destination) for o in ops]
        wanted = [(verb, str(p), str(destination(p)) if destination(p) else None) for p in paths]
        if initial == "needs_approval" and sorted(actual) == sorted(wanted) and snapshot() == expected:
            turn = app.approve(turn.turn_id, turn.digest)
            ok = bool(turn.report and turn.report.succeeded)
            if not ok:
                detail = turn.message
            for p in paths:
                if action in {"copy", "move", "rename"}:
                    expected[destination(p)] = expected[p]
                if action == "delete":
                    expected[bin_dir/p.name] = expected[p]
                if action in {"move", "rename", "delete"}:
                    del expected[p]
                if action == "append":
                    actual_text = p.read_bytes().replace(b"\r\n", b"\n")
                    ok &= actual_text in (b"silver lanternnew note", b"silver lantern\nnew note", b"silver lantern\nnew note\n")
                    expected[p] = p.read_bytes()
    elif turn.report and turn.report.succeeded:
        output = turn.report.results[-1].output or {}
        if action == "list":
            actual = [Path(p) for p in output.get("sample", [])]
            ok = output.get("count") == len(paths) and set(actual) == set(paths)
            if "sort" in query or "newest" in query:
                ok &= actual == paths
        if action == "count":
            ok = output.get("count") == int(codes) and str(output.get("headline", "")).startswith(codes+" ")
        if action == "read":
            ok = "silver lantern" in str(output.get("private", []))
        if action in {"open", "clip"}:
            ok = True
        if action == "folder":
            expected[src/f"New {name} Plans"] = None
            ok = True
        if action == "create":
            expected[src/f"draft-{name}.txt"] = b""
            ok = True
    ok &= calls == ([(action, paths[0])] if action in {"open", "clip"} else [])
    disk = snapshot() == expected
    return ("pass" if ok and disk else "disk mismatch" if not disk else "fail",
            initial, detail.replace(str(root), ".").replace("\n", " ")[:400],
            ", ".join(str(p.relative_to(root)) for p in paths), turn.kind,
            "matched" if disk else "different")


def main():
    model = IntentClassifier.load()
    results = []
    with tempfile.TemporaryDirectory(prefix="sm_english_") as tmp:
        for i, (family, action, codes, query, name, dest) in enumerate(cases(), 1):
            row = exercise(Path(tmp)/str(i), model, action, codes, query, name, dest)
            results.append([family, query, action, *row])
    out = Path("build/sandbox-1000.csv")
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Family", "Command", "Expected", "Result", "Response", "Observed", "Expected sources",
                         "Final response", "Filesystem"])
        writer.writerows(results)
    print(Counter(r[3] for r in results))
    print(Counter(r[0] for r in results if r[3] != "pass"))
    return int(any(r[3] != "pass" for r in results))


if __name__ == "__main__":
    raise SystemExit(main())

