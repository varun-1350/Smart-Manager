"""Show a policy-checked local item in Windows Explorer without opening it."""

import os
import subprocess
from pathlib import Path


def reveal_in_explorer(path: Path) -> None:
    if os.name != "nt":
        raise OSError("File Explorer requires Windows.")
    explorer = Path(os.environ["SystemRoot"]) / "explorer.exe"
    args = [str(path)] if path.parent == path else ["/select,", str(path)]
    subprocess.Popen([str(explorer), *args], shell=False)
