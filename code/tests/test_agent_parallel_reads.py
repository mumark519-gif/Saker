from __future__ import annotations

import asyncio
import threading
import time

from app.agent import engine, parallel_reads
from app.ai.adapters import CompletionResult
from app.services.files import ensure_seed_files


def _calls(*names):
    return [{"name": n, "args": {"query": n}} for n in names]


def test_only_leading_reads_run_early():
    assert parallel_reads.leading_reads(_calls("read_file", "web_search", "fetch_url"), None) == [0, 1, 2]
    # A read after a write must see the write: stop at the first other call.
    assert parallel_reads.leading_reads(_calls("read_file", "read_file", "edit_file", "read_file"), None) == [0, 1]
    assert parallel_reads.leading_reads(_calls("edit_file", "read_file", "read_file"), None) == []
    # One read gains nothing; commands, browser and MCP calls never run early.
    assert parallel_reads.leading_reads(_calls("read_file"), None) == []
    assert parallel_reads.leading_reads(_calls("run_terminal", "look_at_page"), None) == []
    assert parallel_reads.leading_reads(_calls("read_file", "mcp:x"), None) == []
    # A mode that doesn't allow a read stops the run there.
    assert parallel_reads.leading_reads(_calls("read_file", "web_search"), {"read_file"}) == []


def test_prefetch_runs_together_and_keeps_order():
    calls = _calls("web_search", "web_search", "fetch_url", "read_file")

    def slow(name, args):
        time.sleep(0.3)
        return {"ok": True, "name": name, "thread": threading.get_ident()}

    started = time.monotonic()
    out = asyncio.run(parallel_reads.prefetch(calls, [0, 1, 2, 3], slow))
    took = time.monotonic() - started
    assert sorted(out) == [0, 1, 2, 3]
    assert [out[i]["name"] for i in range(4)] == ["web_search", "web_search", "fetch_url", "read_file"]
    assert took < 0.8, took  # one after another would take 1.2 s


def test_prefetch_leaves_out_a_call_that_raises():
    def run(name, args):
        if name == "fetch_url":
            raise RuntimeError("boom")
        return {"ok": True}

    out = asyncio.run(parallel_reads.prefetch(_calls("read_file", "fetch_url"), [0, 1], run))
    assert list(out) == [0]


def _task():
    from app.db import SessionLocal
    from app.models import AgentSurface, AgentTask, AgentTaskStatus, Project, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="Par", description="")
        db.add(project)
        db.commit()
        db.refresh(project)
        ensure_seed_files(project.id, "Par")
        task = AgentTask(user_id=user.id, project_id=project.id, surface=AgentSurface.agent, goal="Research",
                         status=AgentTaskStatus.queued, model_id="anthropic:claude-sonnet-5-6", context={"mode": "agent"}, cloud=True)
        db.add(task)
        db.commit()
        return task.id


def test_agent_round_of_searches_runs_in_parallel_and_results_stay_in_order(auth_client, monkeypatch):
    from app.db import SessionLocal
    from app.models import AgentTaskStatus

    task_id = _task()
    seen: list[str] = []
    rounds = {"n": 0}

    async def fake_complete(model_id, messages, tools=None):
        rounds["n"] += 1
        if rounds["n"] == 1:
            return CompletionResult(text="", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic",
                                    tool_calls=[{"name": "web_search", "args": {"query": f"q{i}"}} for i in range(4)])
        seen.append(messages[-1]["content"])
        return CompletionResult(text="Done.", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic")

    real = engine.execute_tool

    def fake_tool(project_id, name, args, **kw):
        if name == "web_search":
            time.sleep(0.4)
            return {"ok": True, "query": args["query"], "results": []}
        return real(project_id, name, args, **kw)

    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "execute_tool", fake_tool)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    started = time.monotonic()
    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id, approve_dangerous=False))
        assert done.status == AgentTaskStatus.completed, done.error
    took = time.monotonic() - started
    assert took < 1.3, took  # four 0.4 s searches one after another take 1.6 s
    text = seen[0]
    assert text.index('"q0"') < text.index('"q1"') < text.index('"q2"') < text.index('"q3"')


def test_lease_is_renewed_while_a_long_tool_runs(monkeypatch):
    monkeypatch.setattr(threading.Event, "wait", lambda self, timeout=None: time.sleep(0.01) or self.is_set())
    beats = {"n": 0}

    def heartbeat():
        beats["n"] += 1
        return True

    keeper = engine._LeaseKeeper(heartbeat, "t")
    time.sleep(0.2)
    keeper.stop()
    assert beats["n"] >= 3
    after = beats["n"]
    time.sleep(0.1)
    assert beats["n"] <= after + 1
