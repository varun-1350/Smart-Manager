"""Runs the packaged exe's self-check against throw-away folders. Usage:
    python scripts\\smoke_test.py dist\\SmartManager\\SmartManager.exe
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_file():
        print("usage: python scripts\\smoke_test.py <path to SmartManager.exe>")
        return 1
    exe = Path(sys.argv[1]).resolve()
    data = Path(tempfile.mkdtemp(prefix="sm_data_"))
    # Not in the temp folder: that lives under AppData, which is protected by design.
    sandbox = Path(tempfile.mkdtemp(prefix="sm_smoke_", dir=Path.home()))
    (sandbox / "hello.txt").write_text("hello", encoding="utf-8")
    env = {**os.environ, "SMART_MANAGER_HOME": str(data)}
    started = time.monotonic()
    try:
        done = subprocess.run([str(exe), "--self-check", "--sandbox", str(sandbox)], env=env,
                              capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        print("The packaged app didn't finish its self-check within 3 minutes.")
        return 1
    finally:
        seconds = time.monotonic() - started
        log = data / "smartmanager.log"
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(sandbox, ignore_errors=True)
    print(text or done.stdout or done.stderr)
    print(f"exit code {done.returncode}; {seconds:.1f} s (a fresh start, including the checks)")
    return 0 if done.returncode == 0 and "SELF-CHECK PASSED" in text else 1


if __name__ == "__main__":
    raise SystemExit(main())