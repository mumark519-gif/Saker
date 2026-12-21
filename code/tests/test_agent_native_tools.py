from __future__ import annotations

import asyncio

from app.agent import engine
from app.ai.adapters import CompletionResult
from app.services.files import ensure_seed_files


def test_tool_only_turns_never_send_empty_messages(auth_client, tmp_path, monkeypatch):
    from app.db import SessionLocal
    from app.models import AgentSurface, AgentTask, AgentTaskStatus, Project, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="Native", description="")
        db.add(project)
        db.commit()
        db.refresh(project)
        ensure_seed_files(project.id, "Native")
        task = AgentTask(user_id=user.id, project_id=project.id, surface=AgentSurface.agent, goal="What's in the README?",
                         status=AgentTaskStatus.queued, model_id="anthropic:claude-sonnet-5-6", context={"mode": "ask"}, cloud=True)
        db.add(task)
        db.commit()
        task_id = task.id

    replies = iter([
        # A turn that is only a tool call: no text at all.
        CompletionResult(text="", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic",
                         tool_calls=[{"name": "read_file", "args": {"path": "README.md"}}]),
        CompletionResult(text="The README describes the project.", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic"),
    ])
    sent = []

    async def fake_complete(model_id, messages, tools=None):
        sent.append({"messages": [dict(m) for m in messages], "tools": tools})
        return next(replies)

    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id, approve_dangerous=False))
        assert done.status == AgentTaskStatus.completed, done.error
        assert done.result["summary"] == "The README describes the project."

    assert sent[0]["tools"], "tools are sent natively"
    assert "```tool" not in sent[0]["messages"][0]["content"]  # no text-format tool instructions
    second = sent[1]["messages"]
    assert all(str(m["content"]).strip() for m in second), "no empty messages"
    assert "read_file" in second[-2]["content"]  # the model sees which tool it called
