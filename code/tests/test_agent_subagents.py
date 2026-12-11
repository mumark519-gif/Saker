"""Subagents (helpers that explore in their own context, several at once) and long tasks that keep going."""
from __future__ import annotations

import asyncio

from app.agent import engine, subagents
from app.ai.adapters import CompletionResult
from app.services.files import ensure_seed_files


def _task(goal: str, mode: str):
    from app.db import SessionLocal
    from app.models import AgentSurface, AgentTask, AgentTaskStatus, Project, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="Helpers", description="")
        db.add(project)
        db.commit()
        db.refresh(project)
        ensure_seed_files(project.id, "Helpers")
        task = AgentTask(user_id=user.id, project_id=project.id, surface=AgentSurface.agent, goal=goal,
                         status=AgentTaskStatus.queued, model_id="anthropic:claude-sonnet-5-5", context={"mode": mode}, cloud=True)
        db.add(task)
        db.commit()
        return task.id


def _reply(text="", calls=None):
    return CompletionResult(text=text, model_id="m", tokens_in=10, tokens_out=10, provider="anthropic", tool_calls=calls or [])


def _events(task_id):
    from app.db import SessionLocal
    from app.models import AgentEvent

    with SessionLocal() as db:
        return [(e.kind, e.payload) for e in db.query(AgentEvent).filter(AgentEvent.task_id == task_id).all()]


def test_helpers_explore_at_the_same_time_and_report_back(auth_client, monkeypatch):
    from app.db import SessionLocal
    from app.models import AgentTaskStatus

    task_id = _task("Plan how to add dark mode", "plan")
    main_turns = iter([
        _reply(calls=[{"name": "run_subagent", "args": {"name": "Styles", "task": "Where are the styles?"}},
                      {"name": "run_subagent", "args": {"name": "Settings", "task": "Where are user settings kept?"}}]),
        _reply("1. Add a theme switch\n2. Store the choice"),
    ])
    helper_tools, main_messages = [], []

    async def fake_complete(model_id, messages, tools=None):
        if messages[0]["content"] == subagents.SYSTEM:
            question = messages[1]["content"].splitlines()[1]
            if len(messages) == 2:  # first step: read something; try to write too, which a helper can't do
                helper_tools.append({t["function"]["name"] for t in tools or []})
                return _reply(calls=[{"name": "read_file", "args": {"path": "README.md"}},
                                     {"name": "write_file", "args": {"path": "x.txt", "content": "no"}}])
            assert "Helpers can only read" in messages[-1]["content"]
            return _reply(f"Report for: {question}")
        main_messages.append([dict(m) for m in messages])
        return next(main_turns)

    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id))
        assert done.status == AgentTaskStatus.completed, done.error
        assert done.tokens_in == 10 * 2 + 10 * 4  # the main agent's two answers and both helpers' two answers each

    assert len(helper_tools) == 2 and all("write_file" not in t and "run_terminal" not in t for t in helper_tools)
    back = main_messages[1][-1]["content"]
    assert "Report for: Where are the styles?" in back and "Report for: Where are user settings kept?" in back
    kinds = [k for k, _ in _events(task_id)]
    assert kinds.count("subagent_started") == 2 and kinds.count("subagent_finished") == 2
    from app.services import files as file_service
    assert all(e["path"] != "x.txt" for e in file_service.list_tree(done.project_id))


def test_long_tasks_keep_going_and_shorten_old_steps(auth_client, monkeypatch):
    from app.db import SessionLocal
    from app.models import AgentTaskStatus

    task_id = _task("Read every file and explain the project", "ask")
    from app.db import SessionLocal as _S
    from app.models import AgentTask
    from app.services import files as file_service
    with _S() as db:
        file_service.write_file(db.get(AgentTask, task_id).project_id, "big.md", "line of notes\n" * 2000)
    turns = 30  # three times what used to be the limit
    count = {"n": 0}

    async def fake_complete(model_id, messages, tools=None):
        count["n"] += 1
        if count["n"] <= turns:
            return _reply(calls=[{"name": "read_file", "args": {"path": "big.md"}}])
        return _reply("Here's how the project fits together.")

    monkeypatch.setattr(subagents, "COMPACT_AT_CHARS", 3000)
    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id))
        assert done.status == AgentTaskStatus.completed, done.error
    assert "compacted" in [k for k, _ in _events(task_id)]


def test_compaction_keeps_the_goal_and_the_newest_steps():
    messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": "goal " * 10}]
    messages += [{"role": "user" if i % 2 else "assistant", "content": f"step {i} " + "x" * 50000} for i in range(12)]
    assert subagents.compact(messages)
    assert messages[1]["content"] == "goal " * 10
    assert all(len(m["content"]) > 50000 for m in messages[-subagents.KEEP_RECENT:])
    assert all("shortened" in m["content"] for m in messages[2:-subagents.KEEP_RECENT])
    assert not subagents.compact(messages)  # already short enough
