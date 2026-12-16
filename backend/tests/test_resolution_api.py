from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.nlp.confidence import Confidence
from backend.resolution.memory import FolderMemory, WorkspaceStore
from backend.resolution.resolver import FolderResolver
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.services.assistant import Assistant
from backend.storage.db import Database
from backend.storage.settings import SettingsStore

TOKEN = "t" * 32
H = {"X-Session-Token": TOKEN}


class Fake:
    def predict(self, text):
        intent = "LIST" if text.lower().startswith("list") else "UNSUPPORTED"
        return Confidence(intent, 0.95, "UNSUPPORTED", 0.9)


class Env:
    pass


@pytest.fixture
def env(tmp_path):
    base = tmp_path.resolve()
    e = Env()
    e.base, e.docs, e.dl = base, base / "Documents", base / "Downloads"
    for d in (e.docs / "Archive", e.dl / "Archive"):
        d.mkdir(parents=True)
    (e.dl / "Archive" / "x.pdf").write_bytes(b"x")
    policy = PathPolicy(SecurityConfig(allowed_roots=(e.docs, e.dl), protected_paths=(),
                                       default_scope=e.dl))
    db = Database(base / "app.db")
    resolver = FolderResolver(policy, FolderMemory(db, SettingsStore(db)), WorkspaceStore(db))
    e.assistant = Assistant(Fake(), policy, journal_dir=base / "journal",
                            backup_dir=base / "bak", resolver=resolver,
                            today=lambda: date(2026, 10, 28))
    e.client = TestClient(create_app(e.assistant, TOKEN), base_url="http://127.0.0.1")
    return e


def post(env, path, body):
    return env.client.post(f"/api/{path}", json=body, headers=H)


def test_deeper_search_is_opt_in_and_preserves_paths(env):
    directory = env.docs / "one" / "two" / "three" / "Records"
    directory.mkdir(parents=True)
    target = directory / "my   file.txt"
    target.write_text("test")
    query = {"text": "list files in Records"}
    assert post(env, "message", query).json()["can_search_deeper"]
    result = post(env, "message", {**query, "deep_search": True}).json()
    output = result["report"]["results"][0]["output"]
    assert output["entries"] == [{"path": str(target), "is_dir": False}]
    assert post(env, "message", query).json()["kind"] == "blocked"
    assert post(env, "message", {**query, "deep_search": "yes"}).status_code == 422


def test_deeper_search_after_similar_name(env):
    (env.docs / "a" / "b" / "Archives").mkdir(parents=True)
    query = {"text": "list files in Archives"}
    near = post(env, "message", query).json()
    assert near["kind"] == "choose_folder" and near["can_search_deeper"]
    post(env, "reject", {"turn_id": near["turn_id"]})
    assert post(env, "message", {**query, "deep_search": True}).json()["kind"] == "executed"


def test_reveal_checks_token_and_allowed_existing_path(env, monkeypatch):
    calls = []
    monkeypatch.setitem(create_app.__globals__, "reveal_in_explorer", calls.append)
    target = env.dl / "Archive" / "x.pdf"
    assert env.client.post("/api/reveal", json={"path": str(target)}).status_code == 401
    for bad in (env.base, env.docs / "gone.txt", "../x"):
        assert post(env, "reveal", {"path": str(bad)}).status_code == 400
    for path in (target, target.parent):
        assert post(env, "reveal", {"path": str(path)}).status_code == 200
    assert calls == [target, target.parent]


def test_the_new_endpoints_need_the_token(env):
    assert env.client.post("/api/choose", json={"turn_id": "x", "index": 0}).status_code == 401
    assert env.client.get("/api/workspace").status_code == 401
    assert env.client.post("/api/folders/forget", json={"confirm": True}).status_code == 401


def test_a_question_is_sent_with_every_detail_the_panel_needs(env):
    turn = post(env, "message", {"text": "list files in Archive"}).json()
    assert turn["kind"] == "choose_folder" and turn["report"] is None and turn["preview"] is None
    choice = turn["choice"]
    assert choice["name"] == "Archive" and choice["kind"] == "conflict"
    assert [c["index"] for c in choice["candidates"]] == [0, 1]
    first = choice["candidates"][0]
    assert set(first) == {"index", "name", "path", "parent", "found_in", "match", "score",
                          "modified_text", "items", "items_capped"}
    assert first["path"].startswith(str(env.docs)) and first["parent"] == str(env.docs)


def test_choosing_over_http(env):
    turn = post(env, "message", {"text": "list files in Archive"}).json()
    pick = [c["index"] for c in turn["choice"]["candidates"] if c["path"].startswith(str(env.dl))][0]
    done = post(env, "choose", {"turn_id": turn["turn_id"], "index": pick}).json()
    assert done["kind"] == "executed" and "x.pdf" in done["message"]
    again = post(env, "message", {"text": "list files in Archive"}).json()
    assert again["kind"] == "executed"                         # remembered


@pytest.mark.parametrize("body", [
    {"turn_id": "x", "index": "1"}, {"turn_id": "x", "index": True}, {"turn_id": "x", "index": -1},
    {"turn_id": "x", "index": 51}, {"turn_id": "x"}, {"turn_id": "x", "index": 0, "path": "C:\\"},
])
def test_bad_choose_bodies_are_rejected(env, body):
    assert post(env, "choose", body).status_code == 422


def test_an_unknown_or_out_of_range_choice_is_an_error_turn(env):
    assert post(env, "choose", {"turn_id": "nope", "index": 0}).json()["kind"] == "error"
    turn = post(env, "message", {"text": "list files in Archive"}).json()
    assert post(env, "choose", {"turn_id": turn["turn_id"], "index": 9}).json()["kind"] == "error"


def test_workspace_over_http(env):
    assert env.client.get("/api/workspace", headers=H).json() == {
        "available": True, "path": None, "valid": False}
    ok = post(env, "workspace", {"path": str(env.docs)}).json()
    assert ok["path"] == str(env.docs) and ok["valid"] is True
    bad = post(env, "workspace", {"path": str(env.base / "Outside")})
    assert bad.status_code == 400 and "outside" in bad.json()["detail"]
    assert post(env, "workspace", {"path": "x" * 600}).status_code == 422
    assert post(env, "workspace", {"path": None}).json()["path"] is None


def test_forgetting_needs_confirmation(env):
    turn = post(env, "message", {"text": "list files in Archive"}).json()
    post(env, "choose", {"turn_id": turn["turn_id"], "index": 0})
    assert post(env, "folders/forget", {"confirm": False}).status_code == 400
    assert post(env, "folders/forget", {"confirm": True}).json() == {"deleted": 1}
