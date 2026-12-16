"""Run from repository root with python -m scripts.everyday_commands. Uses only synthetic files."""
import os
import tempfile
from pathlib import Path
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from backend.execution.engine import Tools
from backend.nlp.intent_classifier import IntentClassifier
from backend.resolution.resolver import FolderResolver
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.tools.filesystem.common import ToolResult

CASES = """list files in Downloads
show all files in archives
can you show me what's in Downloads?
what's in my Downloads folder?
show every file in Downloads
find PDFs in Downloads
can you find my PDFs in Downloads please?
where are my PDFs?
pdfs in downloads
find pdfs in downlods
find images in Downloads
find PNG files in Downloads
find PDFs and images in Downloads
find all files except images in Downloads
find PDFs in Downloads excluding invoices
find PDFs in Downloads without looking in subfolders
find PDFs in Downloads including subfolders
find files containing budget in the name
find files named budget.pdf
find files containing the word pineapple
how many PDFs are in Downloads?
how much space do PDFs in Downloads take up?
find the largest PDF in Downloads
show me the two newest PDFs in Downloads
find the two newest PDFs in Downloads
find PDFs in Downloads sorted by size
show files in Downloads modified yesterday
find PDFs in Downloads modified in the last 48 hours
find PDFs in Downloads older than 30 days
find PDFs larger than 1 MB in Downloads
find PDFs under 1 MB in Downloads
find PDFs between 1 MB and 3 MB in Downloads
open notes.txt
could you open notes.txt for me?
opne notes.txt
open "project plan.txt"
read notes.txt
what's inside notes.txt?
how big is notes.txt?
copy the path of notes.txt
copy notes.txt to Archive
create a folder named Project Alpha in Downloads
make a new folder called Receipts in Downloads
create a text file called summary.txt in Downloads
rename notes.txt to journal.txt
change the name of notes.txt to journal.txt
move notes.txt to Archive
put notes.txt in Archive
append 'weekly update' to notes.txt
replace 'pineapple' with 'apple' in notes.txt
delete notes.txt
don't delete notes.txt
never delete notes.txt
delete the last line of notes.txt
how do I delete notes.txt?
what would happen if I deleted notes.txt?
show me which files would be deleted if I delete notes.txt
delete PDFs smaller than 1 MB in Downloads
delete all PDFs in Downloads except budget.pdf
delete only the oldest PDF in Downloads
move all PDFs in Downloads except invoices to Archive
move PNG files from Downloads to Pictures
move PDFs larger than 1 MB from Downloads to Archive
find PDFs in Downloads then open the largest
find PDFs in Downloads, open the largest, and move the rest to Archive
create a folder named Receipts then move notes.txt into it
create a file named summary.txt then open it
open it
read notes.txt >> open it
read notes.txt >> rename it to journal.txt
find PDFs in Downloads >> open the largest
find PDFs in Downloads >> sort them by size
list files in Downloads >> show only the PDFs
open missing.txt
open setup.exe
delete
move notes.txt
open Downloads and delete
delete notes.txt if it is empty
delete duplicate PDFs in Downloads
find duplicate PDFs in Downloads
undo that
compress notes.txt into a zip
email notes.txt to Alex
search the web for PDF tools
create a folder named "Project Alpha" in Downloads
create a folder named Project Alpha
find .png files in Downloads
find JPG files in Downloads
find PDFs in Downloads except guide
move all PDFs in Downloads except guide to Archive
find PDFs in Downloads modified in the last 2 days
list PDFs in Downloads
find PDFs in Downloads then sort them by size
find PDFs in Downloads >> open the largest one
list files in Downloads >> delete them
do not move notes.txt to Archive
can you explain how to rename notes.txt to journal.txt?
show me how to create a folder named Receipts
create a folder named Receipts and move notes.txt to Receipts""".splitlines()


def run(model, root, case):
    dl = root / "Downloads"
    folders = (dl, root / "Archive", root / "Pictures")
    for folder in (*folders, dl / "invoices", dl / "a/b/c/archives"):
        folder.mkdir(parents=True)
    for name, size, age in [
        ("budget.pdf", 1200000, 1), ("guide.pdf", 500, 40), ("report.pdf", 2200000, 0),
        ("invoices/bill.pdf", 100, 5), ("photo.jpg", 20, 7), ("map.png", 10, 6),
        ("notes.txt", 25, 8), ("project plan.txt", 22, 9), ("setup.exe", 0, 10),
        ("a/b/c/archives/old.txt", 30, 20),
    ]:
        path = dl / name
        path.write_bytes(b"pineapple\nsecond line" if name == "notes.txt" else b"x" * size)
        stamp = (datetime(2026, 12, 16, 12) - timedelta(days=age)).timestamp()
        os.utime(path, (stamp, stamp))
    policy = PathPolicy(SecurityConfig(folders, (), dl))
    resolver = FolderResolver(policy, SimpleNamespace(lookup=lambda key: None),
                              SimpleNamespace(get=lambda: None))
    calls = []

    def stub(action):
        def record(path):
            calls.append(action + " " + Path(path).name)
            return ToolResult(action, "simulated")
        return record

    def forbid(*args, **kwargs):
        raise AssertionError("Unexpected recycle operation without approval")

    tools = Tools(open_path=stub("open_file"), copy_path_to_clipboard=stub("copy_path_to_clipboard"),
                  move_to_recycle_bin=forbid)
    assistant = Assistant(model, policy, root / "journal", root / "bak", tools=tools,
                          resolver=resolver, today=lambda: date(2026, 12, 16))
    for text in case.split(" >> "):
        calls.clear()
        with patch("backend.tools.filesystem.scan.time") as clock:
            clock.time.return_value = datetime(2026, 12, 16, 13).timestamp()
            turn = assistant.handle(text)
    detail = turn.message
    if turn.prepared:
        detail = " | ".join(op.describe() for op in turn.prepared.operations)
    elif turn.report:
        parts = []
        for result in turn.report.results:
            output = result.output or {}
            if "count" in output:
                parts.append((output.get("headline") or "listing") + " " +
                             ", ".join(output.get("sample", [])) + " ".join(output.get("private", [])))
        detail = " | ".join(parts + calls) or detail
    created = sorted(str(p.relative_to(root)) for p in root.rglob("*")
                     if p.parts[len(root.parts)] in {"Archive", "Pictures", "Downloads"}
                     and p.name in {"Project", "Project Alpha", "Receipts", "summary.txt"})
    if created:
        detail += " [on disk: " + ", ".join(created) + "]"
    return turn.kind, detail.replace(str(dl) + os.sep, "").replace(str(root) + os.sep, "").replace("\n", " ")


if __name__ == "__main__":
    model = IntentClassifier.load()
    with tempfile.TemporaryDirectory() as base:
        for i, case in enumerate(CASES, 1):
            kind, detail = run(model, Path(base) / str(i), case)
            print(i, kind, case, "|", detail)

