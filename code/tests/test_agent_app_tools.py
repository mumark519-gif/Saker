"""Saker Code agent with many tool servers: the tools that matter are offered, the rest load on demand, and a
server's own error text reaches the agent."""
from __future__ import annotations

import asyncio

from app.agent import app_tools, engine
from app.ai.adapters import CompletionResult
from app.services.files import ensure_seed_files

VERBS = ["get", "list", "search", "create", "update", "delete"]


def _specs(server: str, things: list[str]) -> list[dict]:
    return [{"name": f"mcp:{server}:{v}_{t}", "description": f"[MCP:{server}] {v.title()} a {t}.", "parameters": {"type": "object"},
             "mcp_server_id": "x", "mcp_tool": f"{v}_{t}"} for v in VERBS for t in things]


MANY = (_specs("linear", ["issue", "project", "cycle", "team", "comment"])
        + _specs("sentry", ["error", "release", "alert", "event", "replay"])
        + _specs("supabase", ["table", "row", "branch", "function", "log"]))


def test_few_tools_are_all_offered():
    few = _specs("linear", ["issue"])
    assert app_tools.offered(few, "anything", set()) == few


def test_many_servers_offer_what_matters_and_keep_every_server():
    shown = app_tools.offered(MANY, "Fix the Sentry error in checkout and update the Linear issue", set())
    names = {s["name"] for s in shown}
    assert len(shown) == app_tools.MAX_OFFERED
    assert {"mcp:sentry:get_error", "mcp:linear:update_issue"} <= names
    for server in ("linear", "sentry", "supabase"):
        assert sum(n.startswith(f"mcp:{server}:") for n in names) >= 2
    assert [s["name"] for s in shown] == [s["name"] for s in MANY if s["name"] in names]  # stable order


def test_loaded_tools_stay_offered():
    shown = app_tools.offered(MANY, "Fix the Sentry error", {"mcp:supabase:delete_branch"})
    assert "mcp:supabase:delete_branch" in {s["name"] for s in shown}


def test_find_matches_words_and_servers():
    found = [s["name"] for s in app_tools.find(MANY, "query table rows", "supabase")]
    assert found[:2] == ["mcp:supabase:get_table", "mcp:supabase:list_table"] or "mcp:supabase:get_row" in found
    assert all(n.startswith("mcp:supabase:") for n in found)
    assert app_tools.find(MANY, "invoice refund") == []


def test_results_read_as_text():
    assert app_tools.result_text({"content": [{"type": "text", "text": "2 errors"}]}) == "2 errors"
    assert '"count": 2' in app_tools.result_text({"content": [], "structuredContent": {"count": 2}})
    assert app_tools.result_text({"content": []}) == "The tool ran and returned nothing."


def test_server_errors_come_back_in_its_own_words(auth_client, monkeypatch):
    from app.db import SessionLocal
    from app.models import McpServer, User
    from app.services import mcp_access

    monkeypatch.setattr(engine, "_mcp_allowed_for", lambda db, uid: True)
    monkeypatch.setattr(mcp_access, "call_tool", lambda db, row, tool, args: {"ok": True, "result": {
        "isError": True, "content": [{"type": "text", "text": "teamId is required"}]}})
    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        db.add(McpServer(user_id=user.id, name="linear", transport="http", url="https://mcp.linear.app/mcp", enabled=True,
                         status="connected", tools=[{"name": "create_issue"}]))
        db.commit()
        out = engine._execute_mcp_tool(db, user.id, "mcp:linear:create_issue", {})
    assert out == {"ok": False, "error": "linear said: teamId is required"}


def _task(goal):
    from app.db import SessionLocal
    from app.models import AgentSurface, AgentTask, AgentTaskStatus, PlanTier, Project, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        user.plan = PlanTier.pro  # tool servers and changes are on paid plans
        project = Project(owner_id=user.id, name="Apps", description="")
        db.add(project)
        db.commit()
        db.refresh(project)
        ensure_seed_files(project.id, "Apps")
        task = AgentTask(user_id=user.id, project_id=project.id, surface=AgentSurface.agent, goal=goal,
                         status=AgentTaskStatus.queued, model_id="anthropic:claude-sonnet-5-6", context={"mode": "agent"}, cloud=True)
        db.add(task)
        db.commit()
        return task.id


def _model(monkeypatch, replies):
    sent = []
    replies = iter(replies)

    async def fake_complete(model_id, messages, tools=None):
        sent.append({"tools": [t["function"]["name"] for t in tools or []], "messages": [dict(m) for m in messages]})
        return next(replies)

    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    return sent


def _call(name, args):
    return CompletionResult(text="", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic", tool_calls=[{"name": name, "args": args}])


def _say(text):
    return CompletionResult(text=text, model_id="m", tokens_in=1, tokens_out=1, provider="anthropic")


def _run(task_id):
    from app.db import SessionLocal

    from types import SimpleNamespace

    with SessionLocal() as db:
        task = asyncio.run(engine.run_agent_task(db, task_id, approve_dangerous=False))
        return SimpleNamespace(status=task.status, result=dict(task.result or {}), error=task.error)


def test_a_hidden_tool_loads_and_a_change_waits_for_approval_then_runs_exactly_that(auth_client, monkeypatch):
    from app.models import AgentTaskStatus

    task_id = _task("Fix the Sentry error in checkout")
    ran = []
    specs = [{**s, "mcp_read_only": s["mcp_tool"].startswith(("get_", "list_", "search_"))} for s in MANY]
    monkeypatch.setattr(engine, "_mcp_tool_specs", lambda db, uid: specs)
    monkeypatch.setattr(engine, "_execute_mcp_tool", lambda db, uid, name, args: ran.append((name, args)) or {"ok": True, "result": "done"})
    sent = _model(monkeypatch, [_call(app_tools.FIND, {"query": "delete branch", "server": "supabase"}),
                                _call("mcp:supabase:delete_branch", {"id": "preview-1"})])
    paused = _run(task_id)
    assert paused.status == AgentTaskStatus.awaiting_approval and ran == []
    assert paused.result["pending_app"] == {"name": "mcp:supabase:delete_branch", "args": {"id": "preview-1"},
                                            "server": "supabase", "tool": "delete_branch"}
    assert paused.result["pending_command"] == "supabase: delete branch"
    assert app_tools.FIND in sent[0]["tools"] and "mcp:supabase:delete_branch" not in sent[0]["tools"]
    assert "mcp:supabase:delete_branch" in sent[1]["tools"]
    assert sum(n.startswith("mcp:") for n in sent[0]["tools"]) == app_tools.MAX_OFFERED
    assert not any("mcp_read_only" in str(t) for t in sent[0]["tools"])

    monkeypatch.setattr("app.routers.agent.enqueue_task", lambda db, task: db.commit())  # the real one queues and commits
    approved = auth_client.post(f"/api/agent/tasks/{task_id}/approve", json={"approved": True})
    assert approved.status_code == 200, approved.text
    sent = _model(monkeypatch, [_call("mcp:supabase:delete_branch", {"id": "preview-1"}),
                                _call("mcp:supabase:delete_branch", {"id": "preview-2"}),  # a different change asks again
                                ])
    again = _run(task_id)
    assert "User approved this app action" in str(sent[0]["messages"])
    assert ran == [("mcp:supabase:delete_branch", {"id": "preview-1"})]
    assert again.status == AgentTaskStatus.awaiting_approval
    assert again.result["pending_app"]["args"] == {"id": "preview-2"}


def test_reads_run_without_asking(auth_client, monkeypatch):
    from app.models import AgentTaskStatus

    task_id = _task("Fix the Sentry error in checkout")
    ran = []
    specs = [{**s, "mcp_read_only": s["mcp_tool"].startswith(("get_", "list_", "search_"))} for s in MANY]
    monkeypatch.setattr(engine, "_mcp_tool_specs", lambda db, uid: specs)
    monkeypatch.setattr(engine, "_execute_mcp_tool", lambda db, uid, name, args: ran.append(name) or {"ok": True, "result": "1 error"})
    _model(monkeypatch, [_call("mcp:sentry:get_error", {"id": "E1"}), _say("Found it.")])
    done = _run(task_id)
    assert done.status == AgentTaskStatus.completed, done.error
    assert ran == ["mcp:sentry:get_error"]
