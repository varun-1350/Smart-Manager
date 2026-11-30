import os
import shutil
import sqlite3

import pytest

from backend.resolution.matching import FUZZY_CUTOFF, fuzzy_score
from backend.resolution.memory import FolderMemory, WorkspaceStore
from backend.resolution.models import AmbiguousFolder, name_key
from backend.resolution.resolver import FolderResolver
from backend.security.config import SecurityConfig
from backend.security.errors import SecurityError
from backend.security.paths import PathPolicy
from backend.storage.db import SCHEMA_VERSION, Database, _V1
from backend.storage.settings import SettingsStore


# ------------------------------------------------------------------- matching
def test_name_key_ignores_case_spacing_and_separators():
    assert name_key("My_Docs") == name_key("my docs") == name_key("  MY-docs ")


def test_fuzzy_scores():
    assert fuzzy_score("archive", "archive") == 1.0
    assert fuzzy_score("archve", "archive") >= FUZZY_CUTOFF
    assert fuzzy_score("archives", "archive") >= FUZZY_CUTOFF
    assert fuzzy_score("repo", "reports") >= 0.8             # abbreviation
    assert fuzzy_score("banana", "archive") < FUZZY_CUTOFF
    assert fuzzy_score("", "x") == 0.0


# --------------------------------------------------------------------- storage
def test_a_version_1_database_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(_V1)
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()
    db = Database(path)
    with db.connection() as c:
        tables = {r["name"] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"history", "settings", "folder_memory", "app_state", "feedback"} <= tables
        assert c.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 3


def test_folder_memory(tmp_path, monkeypatch):
    db = Database(tmp_path / "a.db")
    settings = SettingsStore(db)
    mem = FolderMemory(db, settings)
    assert mem.lookup("archive") is None
    assert mem.remember("archive", r"D:\A\Archive") is None
    assert mem.lookup("archive") == r"D:\A\Archive"
    mem.remember("archive", r"D:\B\Archive")                   # a newer choice replaces it
    assert mem.lookup("archive") == r"D:\B\Archive"
    mem.forget("archive")
    assert mem.lookup("archive") is None
    monkeypatch.setattr(FolderMemory, "MAX_ROWS", 3)
    for i in range(6):
        mem.remember(f"k{i}", rf"D:\X\k{i}")
    assert [mem.lookup(f"k{i}") for i in range(6)] == [None, None, None, r"D:\X\k3", r"D:\X\k4", r"D:\X\k5"]
    assert mem.clear() == 3 and mem.lookup("k5") is None


def test_memory_can_be_turned_off(tmp_path):
    db = Database(tmp_path / "a.db")
    settings = SettingsStore(db)
    mem = FolderMemory(db, settings)
    settings.set("remember_folders", False)
    assert mem.remember("archive", r"D:\A") is None and mem.lookup("archive") is None
    settings.set("remember_folders", True)
    assert mem.lookup("archive") is None                      # nothing was stored while off


def test_workspace_store(tmp_path):
    ws = WorkspaceStore(Database(tmp_path / "a.db"))
    assert ws.get() is None
    ws.set(r"D:\Work")
    assert ws.get() == r"D:\Work"
    ws.clear()
    assert ws.get() is None


# -------------------------------------------------------------------- resolver
class Env:
    pass


@pytest.fixture
def env(tmp_path):
    base = tmp_path.resolve()
    e = Env()
    e.base = base
    e.docs, e.dl, e.vol = base / "Documents", base / "Downloads", base / "Vol"
    e.ws = e.docs / "Proj"
    for d in (e.ws / "Archive" / "old", e.ws / "Reports" / "2026", e.ws / "Secret" / "Vault",
              e.dl / "Archive", e.dl / "Invoices", e.dl / "My_Docs",
              e.docs / "a" / "b" / "c" / "Hidden", e.vol / "Deep" / "Taxes", e.vol / "Photos"):
        d.mkdir(parents=True)
    e.protected = e.ws / "Secret"
    e.policy = PathPolicy(SecurityConfig(allowed_roots=(e.docs, e.dl, e.vol),
                                         protected_paths=(e.protected,), default_scope=e.dl))
    e.db = Database(base / "app.db")
    e.settings = SettingsStore(e.db)
    e.memory = FolderMemory(e.db, e.settings)
    e.workspace = WorkspaceStore(e.db)
    e.make = lambda **kw: FolderResolver(e.policy, e.memory, e.workspace,
                                         is_drive=lambda r: r == e.vol, **kw)
    e.policy.resolver = e.make()
    return e


def resolve(env, name):
    return env.policy.resolve_folder({"name": name})


def test_a_unique_folder_is_used_automatically(env):
    assert resolve(env, "Invoices") == env.dl / "Invoices"
    assert resolve(env, "invoices") == env.dl / "Invoices"


def test_exact_matching_ignores_case_and_separators(env):
    assert resolve(env, "my docs") == env.dl / "My_Docs"


def test_the_workspace_wins_over_a_same_named_folder_elsewhere(env):
    with pytest.raises(AmbiguousFolder):
        resolve(env, "Archive")                              # no workspace: two candidates
    env.workspace.set(str(env.ws))
    assert resolve(env, "Archive") == env.ws / "Archive"     # workspace first, no question


def test_a_deleted_or_outside_workspace_is_ignored(env):
    env.workspace.set(str(env.base / "Nowhere"))
    with pytest.raises(AmbiguousFolder):
        resolve(env, "Archive")
    (env.base / "Outside").mkdir()
    env.workspace.set(str(env.base / "Outside"))             # not inside an allowed folder
    with pytest.raises(AmbiguousFolder):
        resolve(env, "Archive")


def test_a_conflict_lists_every_candidate_with_details(env):
    with pytest.raises(AmbiguousFolder) as info:
        resolve(env, "Archive")
    choice = info.value.choice
    assert choice.kind == "conflict" and choice.key == "archive"
    by_path = {c.path: c for c in choice.candidates}
    assert set(by_path) == {str(env.ws / "Archive"), str(env.dl / "Archive")}
    ws_c = by_path[str(env.ws / "Archive")]
    assert ws_c.parent == str(env.ws) and ws_c.items == 1 and ws_c.modified > 0
    assert ws_c.match == "exact" and ws_c.found_in == "in Documents"
    assert by_path[str(env.dl / "Archive")].found_in == "in Downloads"
    assert str(env.dl / "Archive") in str(info.value)        # readable fallback text


def test_a_workspace_hit_stops_the_search_before_the_wider_tiers(env, monkeypatch):
    env.workspace.set(str(env.ws))
    seen, real = [], os.scandir

    def spy(p):
        seen.append(str(p))
        return real(p)

    monkeypatch.setattr("backend.resolution.finder.os.scandir", spy)
    assert resolve(env, "Reports") == env.ws / "Reports"
    assert seen and all(s.startswith(str(env.ws)) for s in seen)


def test_the_drive_tier_is_used_only_when_nothing_closer_matches(env):
    assert resolve(env, "Photos") == env.vol / "Photos"
    assert resolve(env, "Taxes") == env.vol / "Deep" / "Taxes"


def test_depth_is_bounded(env):
    with pytest.raises(SecurityError, match="can't find") as info:
        resolve(env, "Hidden")                               # four levels down
    assert not isinstance(info.value, AmbiguousFolder)


def test_a_typo_is_offered_but_never_chosen(env):
    with pytest.raises(AmbiguousFolder) as info:
        resolve(env, "Archve")
    choice = info.value.choice
    assert choice.kind == "uncertain"
    assert {c.path for c in choice.candidates} == {str(env.ws / "Archive"), str(env.dl / "Archive")}
    assert all(c.match == "close" and c.score >= FUZZY_CUTOFF for c in choice.candidates)


def test_an_abbreviation_is_offered_but_never_chosen(env):
    with pytest.raises(AmbiguousFolder) as info:
        resolve(env, "Repo")
    assert [c.path for c in info.value.choice.candidates] == [str(env.ws / "Reports")]


def test_an_unrelated_name_is_just_not_found(env):
    with pytest.raises(SecurityError, match="can't find") as info:
        resolve(env, "Zzzz")
    assert not isinstance(info.value, AmbiguousFolder)


def test_a_limited_search_never_claims_a_unique_match(env):
    env.policy.resolver = env.make(max_dirs=1)
    with pytest.raises(AmbiguousFolder) as info:
        resolve(env, "Proj")
    assert info.value.choice.kind == "uncertain" and "limited" in info.value.choice.message
    assert len(info.value.choice.candidates) == 1


def test_protected_folders_are_never_offered(env):
    for name in ("Secret", "Vault"):
        with pytest.raises(SecurityError, match="can't find"):
            resolve(env, name)


def test_links_are_never_followed_or_offered(env):
    (env.base / "Elsewhere" / "Gem").mkdir(parents=True)
    try:
        os.symlink(env.base / "Elsewhere", env.dl / "Linked", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks aren't permitted here")
    for name in ("Linked", "Gem"):
        with pytest.raises(SecurityError) as info:
            resolve(env, name)
        assert not isinstance(info.value, AmbiguousFolder)


def test_an_unreadable_folder_is_reported_not_returned(env, monkeypatch):
    real = env.policy.resolver._inspect
    monkeypatch.setattr(env.policy.resolver, "_inspect",
                        lambda p: None if p.name == "Invoices" else real(p))
    with pytest.raises(SecurityError, match="can't open"):
        resolve(env, "Invoices")


@pytest.mark.parametrize("bad", ["..", "a/b", "a\\b", "", "-", "con"])
def test_bad_names_are_refused(env, bad):
    with pytest.raises(SecurityError):
        env.policy.resolve_folder({"name": bad})


# ---------------------------------------------------------------------- memory
def test_a_remembered_choice_settles_a_conflict(env):
    env.memory.remember("archive", str(env.dl / "Archive"))
    assert resolve(env, "Archive") == env.dl / "Archive"


def test_a_stale_memory_is_dropped(env):
    env.memory.remember("archive", str(env.dl / "Archive"))
    shutil.rmtree(env.dl / "Archive")
    assert resolve(env, "Archive") == env.ws / "Archive"      # only one left: automatic
    assert env.memory.lookup("archive") is None


def test_a_remembered_folder_outside_the_allowed_ones_is_ignored(env):
    (env.base / "Outside" / "Archive").mkdir(parents=True)
    env.memory.remember("archive", str(env.base / "Outside" / "Archive"))
    with pytest.raises(AmbiguousFolder):
        resolve(env, "Archive")
    assert env.memory.lookup("archive") is None


def test_a_typo_you_resolved_before_is_reused(env):
    env.memory.remember(name_key("Archve"), str(env.dl / "Archive"))
    assert resolve(env, "Archve") == env.dl / "Archive"


def test_a_unique_workspace_hit_beats_memory(env):
    env.memory.remember("archive", str(env.dl / "Archive"))
    env.workspace.set(str(env.ws))
    assert resolve(env, "Archive") == env.ws / "Archive"


def test_memory_off_means_the_conflict_comes_back(env):
    env.settings.set("remember_folders", False)
    env.memory.remember("archive", str(env.dl / "Archive"))
    with pytest.raises(AmbiguousFolder):
        resolve(env, "Archive")


# ------------------------------------------------- choices, scoping, integration
def test_a_choice_for_this_request_wins_and_is_validated(env):
    pick = env.dl / "Archive"
    assert env.policy.with_choices({"archive": str(pick)}).resolve_folder({"name": "Archive"}) == pick
    (env.base / "Outside").mkdir()
    bad = env.policy.with_choices({"archive": str(env.base / "Outside")})
    with pytest.raises(SecurityError, match="no longer available"):
        bad.resolve_folder({"name": "Archive"})
    with pytest.raises(AmbiguousFolder):
        resolve(env, "Archive")                               # the original policy is unchanged


def test_full_paths_are_never_searched(env, monkeypatch):
    monkeypatch.setattr("backend.resolution.finder.os.scandir",
                        lambda p: pytest.fail("a full path must not trigger a search"))
    assert env.policy.resolve_folder({"path": str(env.dl / "Archive")}) == env.dl / "Archive"


def test_relative_paths_and_deep_names_use_the_resolver(env):
    (env.dl / "Invoices" / "a.txt").write_text("x")
    assert env.policy.resolve_existing({"relative": "Invoices\\a.txt"}, mutating=False) == env.dl / "Invoices" / "a.txt"
    assert env.policy.resolve_existing({"name": "Reports"}, mutating=False) == env.ws / "Reports"
    with pytest.raises(SecurityError, match="can't find"):    # a file name is not searched deeply
        env.policy.resolve_existing({"filename": "nothing.txt"}, mutating=False)


def test_notes_and_a_cache_per_preparation(env, monkeypatch):
    scoped = env.policy.scoped()
    calls = []
    real = os.scandir

    def spy(p):
        calls.append(str(p))
        return real(p)

    monkeypatch.setattr("backend.resolution.finder.os.scandir", spy)
    scoped.resolve_folder({"name": "Invoices"})
    first = len(calls)
    scoped.resolve_folder({"name": "Invoices"})
    assert len(calls) == first                                # the second lookup is cached
    assert len(scoped.trace) == 1 and "Invoices" in scoped.trace[0] and "in Downloads" in scoped.trace[0]
    assert env.policy.trace is None                           # the shared policy keeps no state