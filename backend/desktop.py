from __future__ import annotations

import argparse
import secrets
import socket
import threading
import time
from pathlib import Path

from backend.appdirs import is_frozen, resource_dir

DIST = resource_dir() / "frontend" / "dist"


class JsApi:
    """The only thing the page may ask the desktop shell for: the session token."""

    def __init__(self, token: str):
        self._token = token          # underscore: pywebview doesn't expose it by name

    def get_token(self) -> str:
        return self._token


def main() -> int:
    ap = argparse.ArgumentParser(description="Smart Manager desktop app")
    ap.add_argument("--sandbox", help="Allow ONLY this folder (recommended for testing).")
    ap.add_argument("--allow-real-folders", action="store_true")
    args = ap.parse_args()

    if not (DIST / "index.html").is_file():
        print("The interface isn't built yet. Run:\n"
              "  cd frontend\n  npm install\n  npm run build")
        return 1
    try:
        import webview
    except ImportError:
        print("pywebview isn't installed. Run:  pip install pywebview")
        return 1
    token = secrets.token_urlsafe(32)
    window = webview.create_window(
        "Smart Manager", html='<body style="background:#1b1c1f;color:#ececf0;font:16px Segoe UI;'
        'padding:32px">Starting Smart Manager…</body>',
        js_api=JsApi(token), width=1000, height=760, min_size=(700, 500), text_select=True)
    closing = threading.Event()
    failed = threading.Event()

    def serve():
        # The native window can paint while Python loads the NLP and HTTP stacks.
        server = thread = None
        try:
            import uvicorn
            from backend.api.app import create_app
            from backend.serve import build_assistant
            assistant, cfg = build_assistant(args.sandbox, args.allow_real_folders, defer_cleanup=True)
            if closing.is_set():
                return
            print(f"Configured {len(cfg.allowed_roots)} allowed folders.")
            app = create_app(assistant, token)
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
                server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                                       log_level="warning"))
                thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
                thread.start()
                deadline = time.monotonic() + 15
                while not server.started:
                    if closing.wait(0.05):
                        return
                    if not thread.is_alive() or time.monotonic() >= deadline:
                        raise RuntimeError("The local server could not start.")
                if not closing.is_set():
                    window.load_url(f"http://127.0.0.1:{port}/")
                while not closing.wait(0.2):
                    if not thread.is_alive():
                        raise RuntimeError("The local server stopped.")
                app.state.closing = True
                assistant.request_cancel()
                # Drain the active request before releasing the journal and server.
                with app.state.gate:
                    server.should_exit = True
                thread.join()
        except Exception as exc:
            if not closing.is_set():
                failed.set()
                print(f"Startup failed ({type(exc).__name__}). Check the model, permissions and local configuration.")
                window.destroy()
        finally:
            if server:
                server.should_exit = True
            if thread and thread.is_alive():
                thread.join()

    worker = threading.Thread(target=serve, name="SmartManagerBackend")
    window.events.shown += worker.start
    try:
        webview.start(gui="edgechromium" if is_frozen() else None)
    finally:
        closing.set()
        if worker.ident is not None:
            worker.join()
    return int(failed.is_set())


if __name__ == "__main__":
    raise SystemExit(main())