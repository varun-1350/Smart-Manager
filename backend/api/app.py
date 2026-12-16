import hmac
import sqlite3
import threading
from collections import OrderedDict
from backend.services.assistant import revision
from contextlib import contextmanager
from pathlib import Path

from fastapi import BackgroundTasks, APIRouter, Depends, FastAPI, Header, HTTPException, Query
from fastapi import Path as PathParam
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from backend.appdirs import resource_dir
from backend.security.errors import SecurityError

from backend.nlp.intents import FEEDBACK_CHOICES
from .schemas import CleanupIn, RevealIn
from backend.security.pathutil import check_absolute_text
from backend.tools.filesystem.reveal import reveal_in_explorer
from .schemas import (ApproveIn, ChooseIn, ClearIn, FeedbackIn, MessageIn, RejectIn, RunIn, RunUndoIn,
                      SettingIn, UndoIn, WorkspaceIn,ClashIn)
from .serialize import recovery_to_dict, turn_to_dict, undo_outcomes_to_dict


def create_app(assistant, token: str, allowed_hosts=("127.0.0.1", "localhost"),
               ui_dir=None, history=None, settings=None, feedback=None) -> FastAPI:
    if not isinstance(token, str) or len(token) < 16:
        raise ValueError("The session token must be at least 16 characters.")

    history = history if history is not None else getattr(assistant, "history", None)
    settings = settings if settings is not None else getattr(history, "settings", None)
    feedback = feedback if feedback is not None else getattr(assistant, "feedback", None)
    app = FastAPI(title="Smart Manager", docs_url=None, redoc_url=None, openapi_url=None)
    # Refuses any request whose Host isn't loopback (stops DNS-rebinding attacks).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))

    # No CORS middleware on purpose: a web page in your browser can't read replies from us.

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response

    gate = threading.Lock()          # one state-changing request at a time
    app.state.gate = gate
    app.state.closing = False
    approval_results = OrderedDict()
    cleanup_previews = {}

    def require_token(x_session_token: str | None = Header(default=None)) -> None:
        supplied = (x_session_token or "").encode("utf-8")
        if not hmac.compare_digest(supplied, token.encode("utf-8")):
            raise HTTPException(status_code=401, detail="Missing or wrong session token.")

    @contextmanager
    def exclusive():
        if app.state.closing:
            raise HTTPException(503, "Smart Manager is closing.")
        if not gate.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="Another request is still running.")
        try:
            yield
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from None
        except OSError as exc:
            raise HTTPException(503, f"Storage error. Review recovery before retrying: {exc}") from None
        finally:
            gate.release()

    router = APIRouter(prefix="/api", dependencies=[Depends(require_token)])

    @router.post("/message")
    def message(body: MessageIn, x_request_id: str | None = Header(None)):
        with exclusive():
            if body.deep_search:
                return turn_to_dict(assistant.handle(body.text, deep_search=True, request_id=x_request_id))
            return turn_to_dict(assistant.handle(body.text, request_id=x_request_id))

    @router.post("/reveal")
    def reveal(body: RevealIn):
        with exclusive():
            try:
                path = assistant.policy.check(check_absolute_text(body.path), mutating=False, must_exist=True)
                reveal_in_explorer(path)
            except SecurityError as exc:
                raise HTTPException(400, str(exc)) from None
            except OSError:
                raise HTTPException(503, "Could not open File Explorer. Check that the item still exists.") from None
            return {"ok": True}

    @router.post("/approve")
    def approve(body: ApproveIn, x_request_id: str | None = Header(None)):
        with exclusive():
            result = turn_to_dict(assistant.approve(body.turn_id, body.digest, request_id=x_request_id))
            if result["kind"] == "executed":
                approval_results[body.turn_id] = result
                if len(approval_results) > 10:
                    approval_results.popitem(last=False)
            return result

    @router.get("/approval/{turn_id}")
    def approval_status(turn_id: str):
        with exclusive():
            if turn_id in approval_results:
                return approval_results[turn_id]
            raise HTTPException(404, "Outcome unavailable. Check history and recovery before retrying.")

    @router.post("/context/reset")
    def reset_context():
        with exclusive():
            assistant.context.clear()
            approval_results.clear()
        return {"ok": True}

    @router.post("/reject")
    def reject(body: RejectIn):
        with exclusive():
            assistant.reject(body.turn_id)
        return {"ok": True}

    @router.get("/progress")
    def progress():
        return assistant.progress()              # not gated: the UI polls this during a run

    @router.post("/cancel")
    def cancel(x_request_id: str | None = Header(None)):
        if not assistant.request_cancel(x_request_id) and x_request_id:
            raise HTTPException(409, "Request no longer active.")
        return {"ok": True}

    @router.get("/undo")
    def undo_preview(background_tasks: BackgroundTasks):
        with exclusive():
            snapshot = assistant.undo_snapshot()
            cleanup = getattr(assistant, "startup_cleanup", None)
            if cleanup:
                def tidy():
                    with gate:
                        if not app.state.closing:
                            cleanup()
                assistant.startup_cleanup = None
                background_tasks.add_task(tidy)
            return snapshot

    @router.post("/undo/dismiss")
    def undo_dismiss(body: RunIn):
        with exclusive():
            try:
                assistant.dismiss_undo(body.run_id)
            except LookupError:
                raise HTTPException(status_code=404, detail="Unknown change.") from None
        return {"ok": True}

    @router.post("/undo")
    def undo(body: UndoIn):
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Undo needs confirm=true.")
        with exclusive():
            if not body.run_id or not body.revision:
                raise HTTPException(409, "Review the current undo preview first.")
            result = assistant.undo_last(confirmed=True, expected=(body.run_id, body.revision))
            return {"outcomes": undo_outcomes_to_dict(result)}

    @router.get("/interrupted")
    def interrupted():
        with exclusive():
            reports, errors = assistant.interrupted()
            return {"reports": [dict(recovery_to_dict(r), revision=revision(r.undo_steps)) for r in reports], "errors": errors}

    @router.post("/interrupted/dismiss")
    def dismiss(body: RunIn):
        with exclusive():
            try:
                assistant.dismiss_interrupted(body.run_id)
            except LookupError:
                raise HTTPException(status_code=404, detail="Unknown run.") from None
        return {"ok": True}

    @router.post("/interrupted/undo")
    def undo_interrupted(body: RunUndoIn):
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Undo needs confirm=true.")
        with exclusive():
            try:
                outcomes = assistant.undo_interrupted(body.run_id, confirmed=True, expected=body.revision or "")
            except LookupError:
                raise HTTPException(status_code=404, detail="Unknown run.") from None
        return {"outcomes": undo_outcomes_to_dict(outcomes)}

    @router.get("/info")
    def info():
        config = getattr(getattr(assistant, "policy", None), "config", None)
        return {"allowed_folders": [str(p) for p in getattr(config, "allowed_roots", ())]}

    def _need(obj, what):
        if obj is None:
            raise HTTPException(status_code=503, detail=f"{what} isn't available.")
        return obj

    def _guard(fn):
        try:
            return fn()
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503,
                                detail=f"The history database had a problem: {exc}") from None
    @router.post("/clash")
    def clash(body: ClashIn, x_request_id: str | None = Header(None)):
        with exclusive():
            return turn_to_dict(assistant.resolve_clash(body.turn_id, body.mode, body.items, request_id=x_request_id))
    @router.post("/choose")
    def choose(body: ChooseIn, x_request_id: str | None = Header(None)):
        with exclusive():
            return turn_to_dict(assistant.choose(body.turn_id, body.index, request_id=x_request_id))

    @router.get("/workspace")
    def workspace_get():
        return assistant.workspace_info()

    @router.post("/workspace")
    def workspace_set(body: WorkspaceIn):
        with exclusive():
            try:
                return assistant.set_workspace(body.path)
            except SecurityError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from None
            except LookupError:
                raise HTTPException(status_code=503,
                                    detail="Folder resolution isn't available.") from None

    @router.post("/folders/forget")
    def folders_forget(body: ClearIn):
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Forgetting needs confirm=true.")
        with exclusive():
            return {"deleted": assistant.forget_folders()}
    # History and settings never touch your files, so they don't wait for the run gate.
    @router.get("/history")
    def history_list(limit: int = Query(50, ge=1, le=200),
                     before_id: int | None = Query(None, ge=1, le=2**62)):
        store = _need(history, "History")
        items, next_before = _guard(lambda: store.recent(limit, before_id))
        return {"items": items, "next_before": next_before}

    @router.get("/history/{item_id}")
    def history_item(item_id: int = PathParam(..., ge=1, le=2**62)):
        store = _need(history, "History")
        row = _guard(lambda: store.get(item_id))
        if row is None:
            raise HTTPException(status_code=404, detail="No such history entry.")
        return row

    @router.post("/history/clear")
    def history_clear(body: ClearIn):
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Clearing history needs confirm=true.")
        store = _need(history, "History")
        return {"deleted": _guard(store.clear)}

    @router.get("/settings")
    def settings_list():
        return {"settings": _guard(_need(settings, "Settings").describe)}

    @router.post("/settings")
    def settings_set(body: SettingIn):
        store = _need(settings, "Settings")
        try:
            _guard(lambda: store.set(body.key, body.value))
        except KeyError:
            raise HTTPException(status_code=404, detail="Unknown setting.") from None
        return {"settings": _guard(store.describe)}

    @router.get("/maintenance")
    def maintenance_preview(days: int = Query(90, ge=7, le=3650)):
        import time
        with exclusive():
            info = assistant.storage_info(days)
            cleanup_previews.clear()
            cleanup_previews[info["revision"]] = time.monotonic() + 300
            return info

    @router.post("/maintenance/run")
    def maintenance_run(body: CleanupIn):
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Cleaning up needs confirm=true.")
        with exclusive():
            try:
                import time
                if cleanup_previews.pop(body.revision, 0) < time.monotonic():
                    raise HTTPException(409, "Review the current cleanup preview first.")
                return assistant.run_cleanup(body.days, body.revision)
            except RuntimeError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from None
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from None

    @router.get("/feedback")
    def feedback_info():
        store = _need(feedback, "Feedback")
        return {"pending": _guard(store.count_pending),
                "intents": [{"key": k, "label": v} for k, v in FEEDBACK_CHOICES]}

    @router.post("/feedback")
    def feedback_add(body: FeedbackIn):
        store = _need(feedback, "Feedback")
        try:
            _guard(lambda: store.add(body.text, body.intent))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return {"saved": True, "pending": _guard(store.count_pending)}

    @router.post("/feedback/clear")
    def feedback_clear(body: ClearIn):
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Clearing needs confirm=true.")
        store = _need(feedback, "Feedback")
        return {"deleted": _guard(store.clear)}

    app.include_router(router)
    ui = Path(ui_dir) if ui_dir else resource_dir() / "frontend" / "dist"
    if (ui / "index.html").is_file():          # mounted last, so it can never shadow /api
        app.mount("/", StaticFiles(directory=ui, html=True), name="ui")
    return app
