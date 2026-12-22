from __future__ import annotations

import asyncio

from app.agent import engine, loop_guard
from app.ai.adapters import CompletionResult
from app.services.files import ensure_seed_files


def _task(goal: str):
    from app.db import SessionLocal
    from app.models import AgentSurface, AgentTask, AgentTaskStatus, Project, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="Loop", description="")
        db.add(project)
        db.commit()
        db.refresh(project)
        ensure_seed_files(project.id, "Loop")
        task = AgentTask(user_id=user.id, project_id=project.id, surface=AgentSurface.agent, goal=goal,
                         status=AgentTaskStatus.queued, model_id="anthropic:claude-sonnet-5-6", context={"mode": "agent"}, cloud=True)
        db.add(task)
        db.commit()
        return task.id


def _missing_read():
    return CompletionResult(text="", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic",
                            tool_calls=[{"name": "read_file", "args": {"path": "does/not/exist.py"}}])


def test_guard_counts_only_identical_call_and_result():
    g = loop_guard.RepeatGuard()
    assert [g.record("read_file", {"path": "a"}, {"ok": False, "error": "missing"}) for _ in range(3)] == ["", "", "nudge"]
    # Same call, new result (the file appeared): not a failure, never counted.
    assert all(g.record("read_file", {"path": "a"}, {"ok": True, "content": "x"}) == "" for _ in range(10))
    # Volatile fields don't make two results different.
    assert g.record("run_terminal", {"command": "x"}, {"ok": False, "duration_ms": 5}) == ""
    assert g.record("run_terminal", {"command": "x"}, {"ok": False, "duration_ms": 9}) == ""
    assert g.record("read_file", {"path": "a"}, {"ok": False, "error": "missing"}) == ""
    assert g.record("read_file", {"path": "a"}, {"ok": False, "error": "missing"}) == ""
    assert g.record("read_file", {"path": "a"}, {"ok": False, "error": "missing"}) == "stop"


def test_stuck_agent_stops_early_instead_of_burning_the_step_limit(auth_client, monkeypatch):
    from app.db import SessionLocal
    from app.models import AgentTaskStatus

    task_id = _task("Fix the bug")
    calls = {"n": 0}

    async def fake_complete(model_id, messages, tools=None):
        calls["n"] += 1
        return _missing_read()

    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id, approve_dangerous=False))
        assert done.status == AgentTaskStatus.failed
        assert "kept repeating the same step (read_file) and failing" in done.error
        assert done.result["stuck"] is True
    assert calls["n"] == loop_guard.STOP_AT  # was subagents.MAX_STEPS (160) model calls before


def test_nudge_reaches_the_model_and_it_can_recover(auth_client, monkeypatch):
    from app.db import SessionLocal
    from app.models import AgentTaskStatus

    task_id = _task("Read the config")
    replies = iter([_missing_read(), _missing_read(), _missing_read(),
                    CompletionResult(text="The file doesn't exist, so there's nothing to read.", model_id="m",
                                     tokens_in=1, tokens_out=1, provider="anthropic")])
    sent = []

    async def fake_complete(model_id, messages, tools=None):
        sent.append([dict(m) for m in messages])
        return next(replies)

    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id, approve_dangerous=False))
        assert done.status == AgentTaskStatus.completed, done.error
    assert "same arguments 3 times" not in sent[2][-1]["content"]
    assert "same arguments 3 times" in sent[3][-1]["content"]


def test_missing_file_is_a_tool_result_not_a_crash(auth_client):
    from app.agent.tools import execute_tool
    from app.db import SessionLocal
    from app.models import Project, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="Missing", description="")
        db.add(project)
        db.commit()
        db.refresh(project)
        ensure_seed_files(project.id, "Missing")
        pid = project.id
    for name, args in [("read_file", {"path": "nope.py"}),
                       ("edit_file", {"path": "nope.py", "old_string": "a", "new_string": "b"}),
                       ("delete_file", {"path": "nope.py"})]:
        out = execute_tool(pid, name, args)
        assert out["ok"] is False and out["path"] == "nope.py", out
        assert out["error"]
