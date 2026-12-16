import os
import stat

import pytest

from backend.execution.prepare import prepare
from backend.planner.actions import APPROVAL_RISKS
from backend.planner.validator import BASE_RISK
from backend.schemas.plan import ExecutionPlan
from backend.schemas.task import Task
from backend.security.config import SecurityConfig
from backend.security.paths import PathPolicy
from backend.security.preflight import preflight
from backend.tools.filesystem import textedit
from backend.tools.filesystem.common import ToolError

APPEND = {"operation": "append", "text": "hi"}


@pytest.fixture
def env(tmp_path):
    root = tmp_path.resolve() / "Sandbox"
    root.mkdir()
    policy = PathPolicy(SecurityConfig(allowed_roots=(root,), protected_paths=(), default_scope=root))
    return root, policy


def edit_plan(path, **params):
    risk = BASE_RISK["edit_text_file"]
    task = Task(task_id="t1", action="edit_text_file",
                parameters={"target": {"path": str(path)}, **params},
                risk_level=risk, approval_required=risk in APPROVAL_RISKS)
    return ExecutionPlan(plan_id="p", request_id="r", tasks=[task])


def check(env, raw, **params):
    root, policy = env
    f = root / "t.txt"
    f.write_bytes(raw)
    report = preflight(edit_plan(f, **params), policy)
    assert f.read_bytes() == raw                       # the preview never touches the file
    return report


@pytest.mark.parametrize("raw, params, expected", [
    (b"\xff\xfe bad", APPEND, "UTF-8"),
    (b"bin\x00ary", APPEND, "text file"),
    (b"a\r\nb\n", APPEND, "line-ending"),
    (b"a\rb", APPEND, "old-style"),
    (b"cat\n", {"operation": "replace", "old_text": "dog", "new_text": "x"}, "couldn't find"),
    (b"cat\n", {"operation": "replace", "old_text": "cat", "new_text": "cat"}, "wouldn't change"),
])
def test_problems_are_found_at_preview(env, raw, params, expected):
    report = check(env, raw, **params)
    assert not report.ok and expected in report.tasks[0].problems[0]


def test_a_good_edit_passes_the_preview(env):
    assert check(env, b"hello\n", **APPEND).ok
    assert check(env, b"a\r\nb\r\n", **APPEND).ok                    # consistent CRLF is fine
    assert check(env, b"", **APPEND).ok                              # an empty file is fine


def test_size_limits_apply_at_preview(env, monkeypatch):
    monkeypatch.setattr(textedit, "MAX_EDIT_BYTES", 5)
    assert "too large" in check(env, b"123456", **APPEND).tasks[0].problems[0]
    assert "too large" in check(env, b"1234", operation="append", text="xyz").tasks[0].problems[0]


def test_a_read_only_file_is_reported_at_preview(env):
    root, policy = env
    f = root / "t.txt"
    f.write_bytes(b"x\n")
    os.chmod(f, stat.S_IREAD)
    try:
        try:
            open(f, "r+b").close()
        except OSError:
            pass
        else:
            pytest.skip("this account can write to read-only files")
        report = preflight(edit_plan(f, **APPEND), policy)
        assert not report.ok and "read-only or in use" in report.tasks[0].problems[0]
    finally:
        os.chmod(f, stat.S_IWRITE | stat.S_IREAD)


def test_previewing_does_not_modify_the_file(env):
    root, _ = env
    f = root / "t.txt"
    f.write_bytes(b"x\n")
    before = f.stat().st_mtime_ns
    assert textedit.preview_edit(f, "append", text="hi") == []
    assert f.stat().st_mtime_ns == before and f.read_bytes() == b"x\n"


def test_the_preview_and_the_real_edit_agree(env):
    root, _ = env
    for raw in (b"a\r\nb\n", b"\xff\xfe", b"fine\n"):
        f = root / "t.txt"
        f.write_bytes(raw)
        previewed = bool(textedit.preview_edit(f, "append", text="hi"))
        try:
            textedit.edit_text(f, "append", text="hi")
            failed = False
        except ToolError:
            failed = True
        assert previewed == failed


def test_compute_edit_is_pure():
    data, n = textedit.compute_edit(b"cat and cat\r\n", "t.txt", "replace", old_text="cat", new_text="dog")
    assert data == b"dog and dog\r\n" and n == 2
    data, n = textedit.compute_edit(b"a\n", "t.txt", "append", text="b")
    assert data == b"a\nb\n" and n == 0
    with pytest.raises(ToolError):
        textedit.compute_edit(b"a\n", "t.txt", "remove")


def test_the_approval_says_how_many_places_will_change(env):
    root, policy = env
    f = root / "t.txt"
    f.write_bytes(b"cat and cat and cat\n")
    plan = edit_plan(f, operation="replace", old_text="cat", new_text="dog")
    assert "(3 places)" in prepare(plan, policy).operations[0].describe()
    f.write_bytes(b"one cat\n")
    assert "(1 place)" in prepare(plan, policy).operations[0].describe()
    assert prepare(plan, policy).ok


def test_count_replacements_is_none_when_it_cannot_tell(env):
    root, _ = env
    (root / "b.txt").write_bytes(b"\xff\xfe")
    assert textedit.count_replacements(root / "missing.txt", "x") is None
    assert textedit.count_replacements(root / "b.txt", "x") is None
    (root / "c.txt").write_bytes(b"a\r\na\r\n")
    assert textedit.count_replacements(root / "c.txt", "a") == 2