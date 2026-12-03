"""Proof can't be gamed: weakened tests fail it, and code changes need a test."""
from __future__ import annotations

import uuid

from app.agent import proof
from app.services.files import ensure_seed_files
from app.services.sandbox import ExecResult

TEST_BEFORE = "def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2\n"


def _pid(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    from app.config import get_settings

    get_settings.cache_clear()
    pid = uuid.uuid4()
    ensure_seed_files(pid, "T")
    monkeypatch.setattr(proof, "run_command", lambda *a, **k: ExecResult(ok=True, exit_code=0, stdout="ok", stderr=""))
    return pid


def _change(path, before, after):
    return {"path": path, "ok": True, "before": before, "after": after}


def test_paths_recognised_as_tests():
    for p in ("tests/test_x.py", "pkg/test_x.py", "x_test.go", "src/a.test.ts", "web/__tests__/a.js",
              "a.spec.tsx", "src/test/java/FooTest.java"):
        assert proof.is_test_path(p), p
    for p in ("app.py", "src/contest.ts", "testing_utils.md", "latest.py"):
        assert not proof.is_test_path(p), p


def test_deleting_removing_or_skipping_tests_fails(tmp_path, monkeypatch):
    pid = _pid(tmp_path, monkeypatch)
    cases = [
        [_change("tests/test_m.py", TEST_BEFORE, "")],
        [_change("tests/test_m.py", TEST_BEFORE, "def test_a():\n    assert 1\n")],
        [_change("tests/test_m.py", TEST_BEFORE, "import pytest\n\n@pytest.mark.skip\n" + TEST_BEFORE)],
        [_change("src/a.test.ts", "it('a', () => { expect(1).toBe(1) })\nit('b', () => {})\n",
                 "it.only('a', () => { expect(1).toBe(1) })\nit('b', () => {})\n")],
    ]
    for changes in cases:
        record = proof.verify_completion(pid, {"verify_command": "pytest"}, [_change("app.py", "a", "b")] + changes)
        assert record["status"] == "failed", changes
        assert "weakened the tests" in record["reason"]


def test_code_change_without_a_test_is_untested_not_passed(tmp_path, monkeypatch):
    pid = _pid(tmp_path, monkeypatch)
    record = proof.verify_completion(pid, {"verify_command": "pytest"}, [_change("app.py", "x = 1\n", "x = 2\n")])
    assert record["status"] == "untested"
    assert record["tests"]["code_changed"] == ["app.py"]


def test_code_change_with_a_new_test_passes(tmp_path, monkeypatch):
    pid = _pid(tmp_path, monkeypatch)
    record = proof.verify_completion(pid, {"verify_command": "pytest"}, [
        _change("app.py", "x = 1\n", "x = 2\n"),
        _change("tests/test_app.py", TEST_BEFORE, TEST_BEFORE + "\n\ndef test_c():\n    assert 3\n"),
    ])
    assert record["status"] == "passed"
    assert record["tests"]["tests_added_or_updated"] == ["tests/test_app.py"]


def test_non_code_changes_dont_need_tests(tmp_path, monkeypatch):
    pid = _pid(tmp_path, monkeypatch)
    record = proof.verify_completion(pid, {"verify_command": "pytest"}, [
        _change("README.md", "a", "b"), _change("styles/site.css", "a{}", "b{}"),
    ])
    assert record["status"] == "passed"


def test_net_change_is_used_for_files_edited_twice(tmp_path, monkeypatch):
    pid = _pid(tmp_path, monkeypatch)
    # Removed a test, then put it back: no net weakening.
    record = proof.verify_completion(pid, {"verify_command": "pytest"}, [
        _change("tests/test_m.py", TEST_BEFORE, "def test_a():\n    assert 1\n"),
        _change("tests/test_m.py", "def test_a():\n    assert 1\n", TEST_BEFORE + "\n\ndef test_new():\n    assert 4\n"),
        _change("app.py", "x = 1\n", "x = 2\n"),
    ])
    assert record["status"] == "passed"
