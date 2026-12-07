"""Saker Free answers like Claude Free: chat and web search. Doing the work (browser, computer, files, code,
schedules) comes with paid plans."""
from __future__ import annotations

from auth_support import _auth
from billing_support import grant_paid_code
from test_long_conversations import Recording

from app.services import agent_loop

ACTING = {"write_file", "create_document", "run_python", "schedule_task", "browser", "computer"}


def _run(client, headers, monkeypatch, goal):
    project = client.post("/projects", headers=headers, json={"name": "Shop", "description": ""}).json()
    model = Recording([[{"type": "text", "text": "Here you go."}]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": goal, "engine": "agent"}).json()
    done = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert done["status"] == "completed", done.get("error")
    return model.calls[0]


def test_free_answers_and_searches_but_doesnt_act(client, monkeypatch):
    _, headers = _auth(client)
    call = _run(client, headers, monkeypatch, "Build me a website for my bakery")
    tools = set(call["tools"])
    assert "web_search" in tools and not tools & ACTING
    assert "Saker Free" in call["system"]


def test_paid_plans_do_the_work(client, monkeypatch):
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    call = _run(client, headers, monkeypatch, "Build me a website for my bakery")
    assert {"create_document", "schedule_task"} <= set(call["tools"])
    assert "Saker Free" not in call["system"]


def test_a_paid_plan_from_saker_code_counts(client, monkeypatch):
    from app.enterprise.billing import shared

    _, headers = _auth(client)
    monkeypatch.setattr(shared, "entitlement", lambda db, username, fresh=False: {"plan": "max", "usage": {}})
    call = _run(client, headers, monkeypatch, "Schedule a daily news digest")
    assert "schedule_task" in call["tools"]
