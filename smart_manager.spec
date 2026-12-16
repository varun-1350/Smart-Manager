# -*- mode: python ; coding: utf-8 -*-
# Build with:  python -m PyInstaller smart_manager.spec --noconfirm --clean
# (scripts\build.ps1 does everything, including the tests.)
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH)
DEBUG = os.environ.get("SM_DEBUG") == "1"           # a console window, for diagnosing problems

dist_dir = ROOT / "frontend" / "dist"
model_dir = ROOT / "backend" / "nlp" / "models"
if not (dist_dir / "index.html").is_file():
    raise SystemExit("Build the interface first:  cd frontend; npm ci; npm run build")
if not (model_dir / "intent_model.joblib").is_file():
    raise SystemExit("Train the model first:  python -m backend.nlp.training.train")

datas = [(str(dist_dir), "frontend/dist"), (str(model_dir), "backend/nlp/models")]
datas += [(str(ROOT / name), ".") for name in ("LICENSE", "THIRD_PARTY_NOTICES.txt")]
binaries, hidden = [], []
for pkg in ("sklearn", "uvicorn", "send2trash", "webview"):
    hidden += collect_submodules(pkg, filter=lambda name: "tests" not in name.split("."))
for pkg in ("webview", "clr_loader", "pythonnet"):   # the window needs these on Windows
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hidden += h

a = Analysis(
    [str(ROOT / "run_desktop.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "httpx"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SmartManager",
          console=DEBUG, upx=False)                   # no UPX: it triggers antivirus warnings
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="SmartManager")
if os.environ.get("SM_PORTABLE") == "1":
    portable = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="SmartManager-Portable",
                   console=DEBUG, upx=False)
