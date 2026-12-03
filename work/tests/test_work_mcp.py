"""Saker Work uses tool servers connected in Saker Code: reads run, changes wait for approval."""
import json

from auth_support import _auth
from billing_support import grant_paid_code
from test_work_core import _project

from app.services import mcp_bridge, work_core

LINEAR = {"name": "linear", "tools": [
    {"name": "search_issues", "description": "Search issues", "inputSchema": {"type": "object"}, "read_only": True},
    {"name": "create_issue", "description": "Create an issue", "inputSchema": {"type": "object"}, "read_only": False},
]}


class Route:
    provider, model = "test", "test"


def _fake_bridge(monkeypatch, choice):
    calls = []
    monkeypatch.setattr(mcp_bridge, "servers", lambda db, username, fresh=False: [LINEAR])

    def call(db, username, server, tool, arguments, *, allow_write):
        calls.append((server, tool, arguments, allow_write))
        return {"server": server, "tool": tool, "arguments": arguments, "is_error": False,
                "allow_write": allow_write, "result": {"content": [{"type": "text", "text": f"{tool} ok"}]}}

    monkeypatch.setattr(mcp_bridge, "call", call)
    read_choice = {"tool": "search_issues", "arguments": {"query": "login"}}

    def generate(db, job, prompt, **kwargs):
        # Read steps are offered only read-only tools; give them a sensible pick unless a test overrides it.
        picked = choice if ("read-only tool" not in prompt or choice["tool"] == "search_issues"
                            or "refuses" in job.goal) else read_choice
        return json.dumps(picked), Route()

    monkeypatch.setattr(work_core, "_budgeted_generate", generate)
    return calls


def test_mentioned_server_names():
    assert mcp_bridge.mentioned("Check Linear for open bugs", ["linear", "notion"]) == ["linear"]
    assert mcp_bridge.mentioned("summarise my google drive", ["google-drive"]) == ["google-drive"]
    assert mcp_bridge.mentioned("linearly interpolate", ["linear"]) == []


def test_read_step_uses_a_read_only_tool(client, monkeypatch):
    calls = _fake_bridge(monkeypatch, {"tool": "search_issues", "arguments": {"query": "bug"}})
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Find open bugs in Linear and summarize them"}).json()
    assert any(s["capability"] == "mcp.read" for s in job["steps"])
    done = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert done["status"] == "completed", done.get("error")
    assert calls == [("linear", "search_issues", {"query": "bug"}, False)]


def test_read_step_refuses_a_write_tool(client, monkeypatch):
    calls = _fake_bridge(monkeypatch, {"tool": "create_issue", "arguments": {}})
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Find open bugs in Linear and summarize them (refuses)"}).json()
    out = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert out["status"] != "completed" and calls == []


def test_change_waits_for_approval_then_runs_exactly_that(client, monkeypatch):
    calls = _fake_bridge(monkeypatch, {"tool": "create_issue", "arguments": {"title": "Login bug"}})
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Create an issue in Linear for the login bug"}).json()
    assert any(s["capability"] == "mcp.act" for s in job["steps"])
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert waiting["status"] == "waiting_approval", waiting.get("error")
    step = next(s for s in waiting["steps"] if s["id"] == waiting["current_step_id"])
    assert step["input"]["material_terms"] == {"server": "linear", "tool": "create_issue", "arguments": {"title": "Login bug"}}
    assert calls and not any(c[3] for c in calls)  # only the read ran before approval
    approval = waiting["approvals"][0]
    granted = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers, json={
        "scope_hash": approval["scope_hash"], "confirmation_scope_hash": approval["scope_hash"]})
    assert granted.status_code == 200, granted.text
    done = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert done["status"] == "completed", done.get("error")
    assert ("linear", "create_issue", {"title": "Login bug"}, True) in calls


def test_no_servers_means_normal_plans(client, monkeypatch):
    monkeypatch.setattr(mcp_bridge, "servers", lambda db, username, fresh=False: [])
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Find open bugs in Linear and summarize them"}).json()
    assert not any(str(s["capability"]).startswith("mcp.") for s in job["steps"])
