"""Run from repo root: python -m docs.audit.profile_local. Requires psutil."""
import os
import statistics
import tempfile
import time
from pathlib import Path
import psutil


def main():
    p = psutil.Process()
    start = time.perf_counter()
    def mark(label):
        print(label, round((time.perf_counter()-start)*1000, 1), "ms cumulative",
              round(p.memory_info().rss/2**20, 1), "MiB RSS", p.num_handles(), "handles")
    mark("baseline")
    from backend.serve import build_assistant, create_app
    mark("imports")
    from fastapi.testclient import TestClient
    from backend.tools.filesystem.scan import scan
    from backend.execution.file_journal import FileJournal
    from backend.nlp.intent_classifier import IntentClassifier
    with tempfile.TemporaryDirectory() as data, tempfile.TemporaryDirectory(dir=Path.home()) as sandbox:
        os.environ["SMART_MANAGER_HOME"] = data
        root = Path(sandbox)
        (root/"notes.txt").write_text("hello")
        mark("fixture ready")
        model = IntentClassifier.load()
        mark("model")
        del model
        a, _ = build_assistant(sandbox, False)
        mark("assistant")
        token = "t"*32
        with TestClient(create_app(a, token), base_url="http://127.0.0.1", headers={"X-Session-Token":token}) as c:
            def bench(label, func, n=20):
                cpu = time.process_time()
                vals = []
                for _ in range(n):
                    t = time.perf_counter()
                    result = func()
                    vals.append(1000*(time.perf_counter()-t))
                print(label, n, "median/p95/CPU per call ms", *[round(x,2) for x in
                    (statistics.median(vals), sorted(vals)[int(n*.95)-1], (time.process_time()-cpu)*1000/n)])
                return result
            def msg(text):
                r = c.post("/api/message",json={"text":text})
                r.raise_for_status()
                return r.json()
            mark("client")
            print("first",msg("list files")["kind"])
            mark("first response")
            bench("predict",lambda:a.classifier.predict("list files"),100)
            bench("list",lambda:msg("list files"))
            mark("after list")
            bench("undo preview",lambda:c.get("/api/undo").raise_for_status())
            for line in ["", "list files", "read notes.txt", "find PDFs", "create a folder named AuditBox",
                         "delete notes.txt", "rename notes.txt to test.txt", "write hello in notes.txt"]:
                t=msg(line)
                print(repr(line), t["kind"])
                if t["kind"]=="needs_approval":
                    c.post("/api/reject",json={"turn_id":t["turn_id"]}).raise_for_status()
            counter = iter(range(20))
            def create():
                t=msg("create a folder named AuditFolder"+str(next(counter)))
                if t["kind"]=="needs_approval":
                    t=c.post("/api/approve",json={"turn_id":t["turn_id"],"digest":t["digest"]}).json()
                assert t["kind"]=="executed" and t["report"]["succeeded"],t["kind"]
            bench("create through API",create)
            for i in range(2000):
                (root/f"file{i}.txt").touch()
            bench("scan 2k no hits",lambda:scan(root,recursive=True,file_types=["pdf"]))
            bench("find PDFs 2k",lambda:msg("find PDFs"))
            for i in range(1000):
                j=FileJournal(a.journal_dir)
                j.start(str(i),"d",[])
                j.finish("completed")
            mark("1k journals")
            bench("undo 1k",lambda:c.get("/api/undo").raise_for_status())
            bench("recovery 1k",lambda:c.get("/api/interrupted").raise_for_status())
            mark("finished")


if __name__ == "__main__":
    main()
