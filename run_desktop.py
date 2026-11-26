"""Entry point for the packaged app (PyInstaller). Development uses: python -m backend.desktop"""
from backend.desktop import main
from backend.launcher import run

if __name__ == "__main__":
    raise SystemExit(run(main))