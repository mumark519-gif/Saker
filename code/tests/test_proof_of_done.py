"""Saker Code proof of done: an independent final check decides 'proven'."""
from __future__ import annotations

import asyncio
import json
import uuid

from app.agent import engine, proof
from app.ai.adapters import CompletionResult
from app.services.files import ensure_seed_files, project_root
from app.services.sandbox import ExecResult


def _workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    from app.config import get_settings

    get_settings.cache_clear()
    pid = uuid.uuid4()
    ensure_seed_files(pid, "T")
    return pid


def test_detects_project_test_commands(tmp_path, monkeypatch):
    pid = _workspace(tmp_path, monkeypatch)
    root = project_root(pid)
    assert proof.detect_verification_command(pid) is None
    (root / "package.json").write_text(json.dumps({"scripts": {"test": "echo \"Error: no test specified\""}}))
    assert proof.detect_verification_command(pid) is None
    (root / "package.json").write_text(json.dumps({"scripts": {"test": "vitest run"}}))
    assert proof.detect_verification_command(pid) == "npm test"
    (root / "package.json").unlink()
    (root / "tests").mkdir()
    (root / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n")
    assert proof.detect_verification_command(pid) == "python -m pytest -q"
    assert proof.detect_verification_command(pid, {"verify_command": "make check"}) == "make check"


def test_passes_only_when_command_succeeds_and_source_is_untouched(tmp_path, monkeypatch):
    pid = _workspace(tmp_path, monkeypatch)
    changes = [{"path": "app.py", "ok": True}]
    calls = []

    def ok(project_id, command, *, approved=False):
        calls.append((command, approved))
        return ExecResult(ok=True, exit_code=0, stdout="3 passed", stderr="")

    monkeypatch.setattr(proof, "run_command", ok)
    record = proof.verify_completion(pid, {"verify_command": "pytest -q"}, changes)
    assert record["status"] == "passed" and record["independent_final_run"] is True
    assert record["source_unchanged_during_check"] is True and calls == [("pytest -q", True)]

    def tampering(project_id, command, *, approved=False):
        (project_root(project_id) / "app.py").write_text("changed during the check")
        return ExecResult(ok=True, exit_code=0, stdout="", stderr="")

    monkeypatch.setattr(proof, "run_command", tampering)
    record = proof.verify_completion(pid, {"verify_command": "pytest -q"}, changes)
    assert record["status"] == "failed" and "modified source files" in record["reason"]


def test_failures_and_missing_sandbox_are_never_reported_as_passed(tmp_path, monkeypatch):
    pid = _workspace(tmp_path, monkeypatch)
    changes = [{"path": "app.py", "ok": True}]
    monkeypatch.setattr(proof, "run_command",
                        lambda *a, **k: ExecResult(ok=False, exit_code=1, stdout="", stderr="1 failed"))
    assert proof.verify_completion(pid, {"verify_command": "pytest"}, changes)["status"] == "failed"
    monkeypatch.setattr(proof, "run_command",
                        lambda *a, **k: ExecResult(ok=False, exit_code=-1, stdout="", stderr="", blocked=True,
                                                   reason="Docker sandbox unavailable"))
    assert proof.verify_completion(pid, {"verify_command": "pytest"}, changes)["status"] == "unavailable"
    assert proof.verify_completion(pid, {}, changes)["status"] == "unavailable"
    assert proof.verify_completion(pid, {"verify_command": "pytest"}, [])["status"] == "skipped"


def test_engine_repairs_after_a_failed_check_and_marks_task_proven(auth_client, tmp_path, monkeypatch):
    from app.db import SessionLocal
    from app.models import AgentSurface, AgentTask, AgentTaskStatus, Project, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        from app.models import PlanTier
        user.plan = PlanTier.pro  # paid plans change files and run checks; Free only answers
        project = Project(owner_id=user.id, name="Proof", description="")
        db.add(project)
        db.commit()
        db.refresh(project)
        ensure_seed_files(project.id, "Proof")
        task = AgentTask(user_id=user.id, project_id=project.id, surface=AgentSurface.agent,
                         goal="Add a greeting module", status=AgentTaskStatus.queued,
                         model_id="openai:gpt-4o-mini", context={"verify_command": "pytest -q"}, cloud=True)
        db.add(task)
        db.commit()
        task_id = task.id

    replies = iter([
        CompletionResult(text="Writing it.", model_id="m", tokens_in=1, tokens_out=1, provider="openai",
                         tool_calls=[{"name": "write_file", "args": {"path": "greet.py", "content": "x = 1\n"}}]),
        CompletionResult(text="Done.", model_id="m", tokens_in=1, tokens_out=1, provider="openai"),
        CompletionResult(text="Fixed the failure. Done.", model_id="m", tokens_in=1, tokens_out=1, provider="openai"),
    ])
    seen_prompts = []

    async def fake_complete(model_id, messages, tools=None):
        seen_prompts.append(messages[-1]["content"])
        return next(replies)

    outcomes = iter([
        {"status": "failed", "reason": "`pytest -q` exited with code 1.", "command": "pytest -q",
         "stdout_tail": "1 failed", "stderr_tail": ""},
        {"status": "passed", "command": "pytest -q", "independent_final_run": True},
    ])
    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "verify_completion", lambda *a, **k: dict(next(outcomes)))
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)

    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id, approve_dangerous=True))
        assert done.status == AgentTaskStatus.completed
        assert done.result["proven"] is True
        assert done.result["proof"]["status"] == "passed" and done.result["proof"]["repair_cycles"] == 1
    assert any("independent final check and it did not prove the work" in prompt for prompt in seen_prompts)


def test_final_check_runs_only_the_changed_apps_tests(tmp_path, monkeypatch):
    pid = _workspace(tmp_path, monkeypatch)
    root = project_root(pid)
    (root / "tests").mkdir()
    (root / "tests" / "test_market.py").write_text("def test_other_app():\n    assert True\n")
    app = root / "expense-tracker"
    (app / "tests").mkdir(parents=True)
    (app / "tests" / "test_app.py").write_text("import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n")
    (app / ".venv" / "bin").mkdir(parents=True)
    (app / ".venv" / "bin" / "python").write_text("")
    changed = ["expense-tracker/app.py", "expense-tracker/templates/base.html"]
    assert proof.detect_verification_command(pid, None, changed) == \
        "cd expense-tracker && .venv/bin/python -m unittest discover -s tests -q"
    # A change across apps (or at the top) checks the whole project, as before.
    assert proof.detect_verification_command(pid, None, ["expense-tracker/app.py", "src/main.py"]) == "python -m pytest -q"
    # An app folder with no tests of its own falls back to the project's.
    assert proof.detect_verification_command(pid, None, ["docs/notes.md"]) == "python -m pytest -q"
    # pytest-style tests stay with pytest, which also runs them.
    (app / "tests" / "test_more.py").write_text("def test_plain():\n    assert True\n")
    assert proof.detect_verification_command(pid, None, changed) == "cd expense-tracker && .venv/bin/python -m pytest -q"


def test_check_commands_run_without_asking_on_your_computer_too():
    from app.services.sandbox import needs_approval

    for command in ("cd expense-tracker && .venv/bin/python -m unittest discover -s tests -q",
                    "cd expense-tracker && .venv/bin/python -m pytest -q", "cd api && go test ./...", "cargo test"):
        assert not needs_approval(command), command
