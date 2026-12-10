"""Saker multitasks like Claude: many tasks at once (fairly, by plan), lookups in one step at the same time,
and helpers that work on parts of a big job in parallel."""
from __future__ import annotations

import threading
import time

from auth_support import _auth
from billing_support import grant_paid_code
from test_media_editing import _tool

from app.services import agent_helpers, agent_loop


def _paid(client):
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "Research", "description": ""}).json()
    return headers, project


def test_lookups_in_one_step_run_at_the_same_time(client, monkeypatch):
    headers, project = _paid(client)
    turns = [[_tool("web_search", {"query": f"bakery {n}"}, f"s{n}") for n in range(4)],
             [{"type": "text", "text": "Found all four."}]]

    def model(**kw):
        blocks = turns.pop(0)
        for b in blocks:
            if b["type"] == "text":
                kw["on_text"](b["text"])
        return {"content": blocks, "stop_reason": "end_turn", "input_tokens": 10, "output_tokens": 10}

    monkeypatch.setattr(agent_loop, "call_model", model)
    at_once, peak, lock = [0], [0], threading.Lock()

    def slow_search(query):
        with lock:
            at_once[0] += 1
            peak[0] = max(peak[0], at_once[0])
        time.sleep(0.25)
        with lock:
            at_once[0] -= 1
        return [{"title": query, "url": f"https://example.com/{query.split()[-1]}", "content": "ok"}]

    monkeypatch.setattr(agent_loop, "search_web", slow_search)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Find 4 bakeries", "engine": "agent"}).json()
    started = time.monotonic()
    done = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert done["status"] == "completed", done.get("error")
    assert peak[0] >= 2 and time.monotonic() - started < 0.9  # four 0.25 s searches, not one after another
    tools = [e for e in done["agent"]["transcript"] if e["type"] == "tool"]
    assert len(tools) == 4 and all(e["status"] == "done" for e in tools)


def test_helpers_work_on_parts_in_parallel_and_report_back(client, monkeypatch):
    headers, project = _paid(client)
    main_turns = [[_tool("run_helpers", {"helpers": [
        {"title": "Acme", "instruction": "Research Acme's pricing."},
        {"title": "Globex", "instruction": "Research Globex's pricing."},
        {"title": "Initech", "instruction": "Research Initech's pricing."}]}, "h1")],
        [{"type": "text", "text": "Here is the comparison."}]]
    seen_by_main = []
    running, peak, lock = [0], [0], threading.Lock()

    def model(**kw):
        if kw["system"] == agent_helpers.SYSTEM:  # a helper
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            time.sleep(0.2)
            with lock:
                running[0] -= 1
            name = kw["messages"][0]["content"].split("'")[0].split()[-1]
            return {"content": [{"type": "text", "text": f"{name} costs $10."}], "stop_reason": "end_turn",
                    "input_tokens": 100, "output_tokens": 50}
        blocks = main_turns.pop(0)
        seen_by_main.append(kw["messages"][-1])
        for b in blocks:
            if b["type"] == "text":
                kw["on_text"](b["text"])
        return {"content": blocks, "stop_reason": "end_turn", "input_tokens": 10, "output_tokens": 10}

    monkeypatch.setattr(agent_loop, "call_model", model)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Compare 3 vendors", "engine": "agent"}).json()
    done = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert done["status"] == "completed", done.get("error")
    assert peak[0] == 3  # all three helpers at once
    report = str(seen_by_main[-1])
    assert "Acme costs $10." in report and "Globex costs $10." in report and "Initech costs $10." in report
    entry = next(e for e in done["agent"]["transcript"] if e.get("tool") == "run_helpers")
    assert entry["label"] == "Sent 3 helpers" and len(entry["helpers"]) == 3
    assert done["agent"]["transcript"][-1]["text"] == "Here is the comparison."


def test_each_person_gets_tasks_at_once_by_plan_and_others_are_not_blocked(client, monkeypatch):
    from app.database import SessionLocal

    free_headers = _auth(client)[1]
    free_project = client.post("/projects", headers=free_headers, json={"name": "A", "description": ""}).json()
    paid_headers, paid_project = _paid(client)
    started = []
    monkeypatch.setattr(agent_loop, "_run_claimed", lambda job_id, token: started.append(job_id))
    agent_loop._active.clear()

    def make(headers, project, goal):
        return client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": goal, "engine": "agent"}).json()["id"]

    free_jobs = [make(free_headers, free_project, f"free {n}") for n in range(3)]
    paid_jobs = [make(paid_headers, paid_project, f"paid {n}") for n in range(4)]
    # Queue them for the worker, as the run button does in production.
    from app.models import WorkJob
    with SessionLocal() as db:
        for jid in free_jobs + paid_jobs:
            row = db.get(WorkJob, jid)
            row.status, row.runner_token, row.runner_lease_expires_at = "pending", None, None
        db.commit()
    started.clear()
    agent_loop._active.clear()
    with SessionLocal() as db:
        for _ in range(10):
            agent_loop.process_next(db)
    assert sum(1 for j in started if j in free_jobs) == 1  # Free: one at a time
    assert sum(1 for j in started if j in paid_jobs) == 3  # Pro: three at once
    agent_loop._active.clear()


def test_helpers_build_things_on_the_shared_cloud_computer(client, monkeypatch):
    from app.services import agent_code

    headers, project = _paid(client)
    monkeypatch.setattr(agent_code, "_key", lambda: "e2b_test")
    boxes = []
    monkeypatch.setattr(agent_code, "_box", lambda agent: boxes.append(1) or agent.update(sandbox_id="sbx_shared"))
    ran = []

    def fake_command(agent, username, command, inputs=None, timeout=None):
        ran.append((agent["sandbox_id"], command))
        name = command.split()[-1]
        return "built\n[exit code 0]", [{"id": f"a-{name}", "title": name, "kind": "html", "url": f"/api/v1/artifacts/{name}", "size": 10}]

    monkeypatch.setattr(agent_code, "run_command", fake_command)
    monkeypatch.setattr(agent_code, "stop", lambda agent: None)
    main_turns = [[_tool("run_helpers", {"helpers": [
        {"title": "Home page", "instruction": "Build home.html in /home/user/work/part1."},
        {"title": "Menu page", "instruction": "Build menu.html in /home/user/work/part2."}]}, "h1")],
        [{"type": "text", "text": "Both pages are built."}]]
    helper_turn = {}

    def model(**kw):
        if kw["system"].startswith(agent_helpers.SYSTEM):
            assert "run_command" in [t["name"] for t in kw["tools"]] and agent_helpers.COMPUTER_NOTE in kw["system"]
            page = kw["messages"][0]["content"].split()[1]
            if helper_turn.get(page):
                return {"content": [{"type": "text", "text": f"Made {page}."}], "stop_reason": "end_turn", "input_tokens": 5, "output_tokens": 5}
            helper_turn[page] = True
            return {"content": [_tool("run_command", {"command": f"python3 build.py > /home/user/output/{page}"}, f"c-{page}")],
                    "stop_reason": "tool_use", "input_tokens": 5, "output_tokens": 5}
        blocks = main_turns.pop(0)
        for b in blocks:
            if b["type"] == "text":
                kw["on_text"](b["text"])
        return {"content": blocks, "stop_reason": "end_turn", "input_tokens": 10, "output_tokens": 10}

    monkeypatch.setattr(agent_loop, "call_model", model)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Build a 2-page site", "engine": "agent"}).json()
    done = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert done["status"] == "completed", done.get("error")
    assert len(boxes) == 1 and {sid for sid, _ in ran} == {"sbx_shared"} and len(ran) == 2
    assert sorted(a["title"] for a in done["artifacts"]) == ["/home/user/output/home.html", "/home/user/output/menu.html"]
    assert sum(1 for e in done["agent"]["transcript"] if e["type"] == "file") == 2
