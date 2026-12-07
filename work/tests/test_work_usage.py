"""Saker Work shares Saker Code's 5-hour and weekly limits."""
from auth_support import _auth
from test_work_core import _project

from app.enterprise.billing import shared
from app.services import agent_loop, work_usage

GOAL = "Prepare a project summary."


def _usage(blocked=None, percent=20):
    window = {"used": 2_000, "limit": 10_000, "percent": percent, "resets_at": "2026-12-07T20:00:00+00:00"}
    return {"plan": "pro", "plan_name": "Pro", "session": window, "weekly": {**window, "limit": 35_000},
            "extra_credits": 0, "blocked": blocked,
            "message": "You've reached your 5-hour limit. It resets at 8:00 PM UTC." if blocked else None}


def test_usage_shows_the_shared_limits(client, monkeypatch):
    monkeypatch.setattr(shared, "entitlement", lambda db, username, fresh=False: {"plan": "pro", "usage": _usage()})
    _, headers = _auth(client)
    usage = client.get("/work/usage", headers=headers).json()
    assert usage["connected"] and usage["session"]["percent"] == 20 and usage["weekly"]["limit"] == 35_000
    assert usage["blocked"] is None and usage["task_cap"]["max_total_cost_usd"] > 0


def test_new_tasks_wait_when_a_limit_is_reached(client, monkeypatch):
    monkeypatch.setattr(shared, "entitlement", lambda db, username, fresh=False: {"plan": "pro", "usage": _usage("session")})
    _, headers = _auth(client)
    project = _project(client, headers)
    blocked = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": GOAL, "engine": "agent"})
    assert blocked.status_code == 429 and "resets at" in blocked.json()["detail"]


def test_each_model_call_is_reported_once_even_after_a_failed_report(monkeypatch):
    import types

    sent = []
    outcome = {"ok": False}

    def report(db, username, cost, key, meta=None):
        sent.append((round(cost, 4), key))
        return _usage() if outcome["ok"] else None

    monkeypatch.setattr(shared, "report_usage", report)
    job = types.SimpleNamespace(id="job1", username="u", kind="agent")
    state = {}
    assert work_usage.report(None, job, state, 0.05) is None  # Code was unreachable
    outcome["ok"] = True
    work_usage.report(None, job, state, 0.08)  # includes the 0.05 that wasn't counted
    work_usage.report(None, job, state, 0.08)  # nothing new
    assert sent == [(0.05, "job1:1"), (0.08, "job1:1")] and state["usage_reported_usd"] == 0.08


def test_a_task_stops_cleanly_at_the_limit(client, monkeypatch):
    from test_agent_loop import FakeModel, _start, _text, _tool

    monkeypatch.setattr(shared, "entitlement", lambda db, username, fresh=False: {"plan": "pro", "usage": _usage()})
    monkeypatch.setattr(shared, "report_usage", lambda db, username, cost, key, meta=None: _usage("session"))
    model = FakeModel([[_text("Searching."), _tool("web_search", {"query": "x"})], [_text("never reached")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    job = _start(client, headers, "Research x")
    assert job["status"] == "completed" and len(model.calls) == 1
    limit = [e for e in job["agent"]["transcript"] if e["type"] == "limit"][0]
    assert "5-hour limit" in limit["text"] and limit["resets_at"]
