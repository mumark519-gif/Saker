"""Saker for Chrome: link a browser with a code, run steps in it, ask before each new website."""
from __future__ import annotations

import time

from auth_support import _auth
from test_agent_loop import FakeModel, _start, _text, _tool

from app.database import SessionLocal
from app.services import agent_loop, chrome_link


def _play_extension(monkeypatch, token, script):
    """Plays the extension on the same thread: whenever Saker waits for Chrome, one poll-and-answer happens."""
    real_sleep = time.sleep

    def tick(_seconds):
        with SessionLocal() as db:
            device = chrome_link.device_for(db, token)
            step = chrome_link.next_command(db, device, wait=0)
            if step:
                result = script(step)
                chrome_link.finish(db, device, step["id"], "error" not in result, result)
        real_sleep(0)

    monkeypatch.setattr(chrome_link.time, "sleep", tick)


def _online(token):
    with SessionLocal() as db:
        chrome_link.next_command(db, chrome_link.device_for(db, token), wait=0)  # the extension has polled: it's online


def test_pairing_codes_work_once_and_unknown_tokens_are_refused(client):
    _, headers = _auth(client)
    code = client.post("/api/v1/chrome/code", headers=headers).json()["code"]
    assert client.post("/api/v1/chrome/pair", json={"code": "NOPE-NOPE-NOPE"}).status_code == 400
    token = client.post("/api/v1/chrome/pair", json={"code": code.lower(), "name": "Chrome on Mac"}).json()["token"]
    assert client.post("/api/v1/chrome/pair", json={"code": code}).status_code == 400  # used up
    assert client.get("/api/v1/chrome/next", headers={"X-Saker-Chrome": "bad"}).status_code == 401
    devices = client.get("/api/v1/chrome/devices", headers=headers).json()["devices"]
    assert [d["name"] for d in devices] == ["Chrome on Mac"]
    assert client.delete(f"/api/v1/chrome/devices/{devices[0]['id']}", headers=headers).status_code == 204
    assert client.get("/api/v1/chrome/next", headers={"X-Saker-Chrome": token}).status_code == 401


def test_saker_asks_before_a_new_site_then_works_in_the_persons_chrome(client, monkeypatch):
    monkeypatch.setattr(chrome_link, "STEP_TIMEOUT", 10.0)
    _, headers = _auth(client)
    code = client.post("/api/v1/chrome/code", headers=headers).json()["code"]
    token = client.post("/api/v1/chrome/pair", json={"code": code}).json()["token"]
    seen = []

    def script(step):
        seen.append((step["action"], step["args"]))
        if step["action"] == "open":
            return {"tab": 7, "title": "Inbox", "url": "https://mail.example.com/inbox", "text": "Inbox\n[1] link: Invoice from Acme"}
        if step["action"] == "click":
            return {"tab": 7, "title": "Invoice", "url": "https://mail.example.com/m/1", "text": "Invoice total: $420"}
        return {"error": "unexpected"}

    _online(token)
    _play_extension(monkeypatch, token, script)
    model = FakeModel([
        [_tool("my_chrome", {"action": "open", "url": "mail.example.com"}, "c1")],
        [_tool("my_chrome", {"action": "click", "tab": 7, "ref": 1}, "c2")],
        [_tool("my_chrome", {"action": "open", "url": "https://mail.example.com/settings"}, "c3")],
        [_text("The invoice is $420.")],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    if True:
        job = _start(client, headers, "What's the total on the Acme invoice in my email?")
        assert "my_chrome" in model.calls[0]["tools"]
        assert job["status"] == "waiting_approval" and not seen  # nothing happened in Chrome yet
        assert job["agent"]["transcript"][-1]["label"] == "Let Saker use mail.example.com in your Chrome"
        done = client.post(f"/work/jobs/{job['id']}/agent/decision", headers=headers, json={"approve": True}).json()
        assert done["status"] == "completed", done.get("error")
        assert [a for a, _ in seen] == ["open", "click", "open"]  # the same site again didn't ask twice
        assert seen[0][1] == {"url": "https://mail.example.com", "job": job["id"]}
        assert "Invoice total: $420" in model.calls[2]["messages"][-1]["content"][0]["content"]


def test_without_a_linked_chrome_the_tool_is_hidden(client, monkeypatch):
    model = FakeModel([[_text("Hi")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    _start(client, headers, "Hello")
    assert "my_chrome" not in model.calls[0]["tools"]


def test_tasks_start_from_the_side_panel_on_the_shared_tab(client, monkeypatch):
    _, headers = _auth(client)
    code = client.post("/api/v1/chrome/code", headers=headers).json()["code"]
    token = client.post("/api/v1/chrome/pair", json={"code": code}).json()["token"]
    chrome = {"X-Saker-Chrome": token}
    assert client.post("/api/v1/chrome/tasks", json={"goal": "Summarise this"}, headers={"X-Saker-Chrome": "bad"}).status_code == 401
    assert client.post("/api/v1/chrome/tasks", json={"goal": "   "}, headers=chrome).status_code == 422

    started = client.post("/api/v1/chrome/tasks", headers=chrome, json={
        "goal": "Summarise this article", "tab": {"id": 42, "url": "https://news.example.com/a", "title": "Big news"}})
    assert started.status_code == 201, started.text
    task = started.json()
    assert task["title"] == "Summarise this article" and task["url"].endswith(f"/#/run/{task['id']}")
    # It's the person's own task, in their project, and Saker knows which tab they shared.
    job = client.get(f"/work/jobs/{task['id']}", headers=headers).json()
    assert "my_chrome with tab 42" in job["goal"] and "Big news" in job["goal"]

    model = FakeModel([[_text("It's about a big announcement.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    client.post(f"/work/jobs/{task['id']}/run", headers=headers)
    status = client.get(f"/api/v1/chrome/tasks/{task['id']}", headers=chrome).json()
    assert status["status"] == "completed" and status["answer"] == "It's about a big announcement."

    # Another person's Chrome can't see or stop it.
    _, other = _auth(client)
    other_code = client.post("/api/v1/chrome/code", headers=other).json()["code"]
    other_chrome = {"X-Saker-Chrome": client.post("/api/v1/chrome/pair", json={"code": other_code}).json()["token"]}
    assert client.get(f"/api/v1/chrome/tasks/{task['id']}", headers=other_chrome).status_code == 404
    assert client.post(f"/api/v1/chrome/tasks/{task['id']}/stop", headers=other_chrome).status_code == 404

    # Stopping from the panel.
    second = client.post("/api/v1/chrome/tasks", headers=chrome, json={"goal": "Check my inbox"}).json()
    stopped = client.post(f"/api/v1/chrome/tasks/{second['id']}/stop", headers=chrome).json()
    assert stopped["status"] == "cancelled"


def test_side_panel_modes_models_and_several_tabs(client, monkeypatch):
    _, headers = _auth(client)
    code = client.post("/api/v1/chrome/code", headers=headers).json()["code"]
    chrome = {"X-Saker-Chrome": client.post("/api/v1/chrome/pair", json={"code": code}).json()["token"]}

    # The model picker gets the same choices as Saker's message bar.
    choices = client.get("/api/v1/chrome/models", headers=chrome).json()
    assert choices["default_model"] == "auto" and any(m["id"] == "auto" for m in choices["models"])
    assert client.get("/api/v1/chrome/models", headers={"X-Saker-Chrome": "bad"}).status_code == 401

    # Plan first: Saker shows a plan once, then works on its own.
    planned = client.post("/api/v1/chrome/tasks", headers=chrome, json={"goal": "Tidy my calendar", "mode": "plan"}).json()
    job = client.get(f"/work/jobs/{planned['id']}", headers=headers).json()
    assert "Plan first" in job["goal"]

    # Ask first runs in "ask before acting" mode; an unknown model is refused.
    asked = client.post("/api/v1/chrome/tasks", headers=chrome, json={"goal": "Reply to Sam", "mode": "ask"})
    assert asked.status_code == 201
    with SessionLocal() as db:
        from app.models import WorkJob
        assert db.get(WorkJob, asked.json()["id"]).plan_json["mode"] == "together"
    assert client.post("/api/v1/chrome/tasks", headers=chrome, json={"goal": "x", "model": "nope"}).status_code == 422
    assert client.post("/api/v1/chrome/tasks", headers=chrome, json={"goal": "x", "mode": "wild"}).status_code == 422

    # Several shared tabs are listed for Saker, the one in front first, without repeats.
    multi = client.post("/api/v1/chrome/tasks", headers=chrome, json={
        "goal": "Compare these prices",
        "tab": {"id": 7, "url": "https://shop-a.example/p", "title": "Shop A"},
        "tabs": [{"id": 7, "url": "https://shop-a.example/p", "title": "Shop A"},
                 {"id": 9, "url": "https://shop-b.example/p", "title": "Shop B"}]}).json()
    goal = client.get(f"/work/jobs/{multi['id']}", headers=headers).json()["goal"]
    assert "tab 7" in goal and "tab 9" in goal and goal.count("tab 7") == 1 and goal.index("tab 7") < goal.index("tab 9")


def test_steps_are_checked_before_they_reach_chrome():
    import pytest

    action, clean = chrome_link.clean_step({"action": "key", "tab": "3", "keys": "ctrl+a"})
    assert action == "key" and clean == {"tab": 3, "keys": "ctrl+a"}
    assert chrome_link.clean_step({"action": "click", "tab": 1, "x": 10.26, "y": 20})[1] == {"tab": 1, "x": 10.3, "y": 20.0}
    assert chrome_link.clean_step({"action": "wait", "tab": 1, "seconds": 99})[1]["seconds"] == 10.0
    for bad in ({"action": "click", "tab": 1}, {"action": "read"}, {"action": "navigate", "tab": 1, "url": "chrome://settings"},
                {"action": "find", "tab": 1}, {"action": "select", "tab": 1, "ref": 2}, {"action": "nope"},
                {"action": "batch", "steps": [{"action": "batch"}]}, {"action": "batch", "steps": [{"action": "tabs"}] * 2},
                {"action": "batch", "steps": [{"action": "read", "tab": 1}] * 13}):
        with pytest.raises(chrome_link.ChromeError):
            chrome_link.clean_step(bad)
    _, batch = chrome_link.clean_step({"action": "batch", "steps": [
        {"action": "type", "tab": 4, "ref": 2, "text": "Umar"}, {"action": "navigate", "tab": 4, "url": "shop.example.com/cart"}]})
    assert batch["steps"] == [{"action": "type", "tab": 4, "ref": 2, "text": "Umar", "submit": False},
                              {"action": "navigate", "tab": 4, "url": "https://shop.example.com/cart"}]
    assert chrome_link.urls_in({"action": "batch", "steps": batch["steps"]}) == ["https://shop.example.com/cart"]


def test_a_batch_that_goes_to_a_new_site_asks_first_then_runs_in_one_go(client, monkeypatch):
    monkeypatch.setattr(chrome_link, "STEP_TIMEOUT", 10.0)
    _, headers = _auth(client)
    code = client.post("/api/v1/chrome/code", headers=headers).json()["code"]
    token = client.post("/api/v1/chrome/pair", json={"code": code}).json()["token"]
    seen = []

    def script(step):
        seen.append(step)
        return {"tab": 4, "title": "Cart", "url": "https://shop.example.com/cart", "text": "Cart: 1 item",
                "steps": [{"action": "navigate", "ok": True}, {"action": "click", "ok": True, "note": "Clicked Checkout"}]}

    _online(token)
    _play_extension(monkeypatch, token, script)
    model = FakeModel([
        [_tool("my_chrome", {"action": "batch", "steps": [
            {"action": "navigate", "tab": 4, "url": "https://shop.example.com/cart"}, {"action": "click", "tab": 4, "ref": 9}]}, "b1")],
        [_text("Your cart has 1 item.")],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = _start(client, headers, "Check my cart")
    assert job["status"] == "waiting_approval" and not seen
    assert job["agent"]["transcript"][-1]["label"] == "Let Saker use shop.example.com in your Chrome"
    done = client.post(f"/work/jobs/{job['id']}/agent/decision", headers=headers, json={"approve": True}).json()
    assert done["status"] == "completed", done.get("error")
    assert seen[0]["action"] == "batch" and len(seen[0]["args"]["steps"]) == 2 and seen[0]["args"]["job"] == job["id"]
    told = model.calls[1]["messages"][-1]["content"][0]["content"]
    assert "1. navigate: done" in told and "2. click: done — Clicked Checkout" in told
    with SessionLocal() as db:
        from app.models import WorkJob
        assert "shop.example.com" in (db.get(WorkJob, job["id"]).plan_json or {}).get("chrome_sites", [])


def test_the_side_panel_is_a_chat_follow_ups_and_approvals(client, monkeypatch):
    _, headers = _auth(client)
    code = client.post("/api/v1/chrome/code", headers=headers).json()["code"]
    chrome = {"X-Saker-Chrome": client.post("/api/v1/chrome/pair", json={"code": code}).json()["token"]}
    task = client.post("/api/v1/chrome/tasks", headers=chrome, json={
        "goal": "Summarise this", "tab": {"id": 3, "url": "https://news.example.com/a", "title": "News"}}).json()
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([[_text("It's about **rain**.")], [_text("Two sources agree.")]]))
    client.post(f"/work/jobs/{task['id']}/run", headers=headers)
    first = client.get(f"/api/v1/chrome/tasks/{task['id']}", headers=chrome).json()
    assert first["turns"] == [{"user": "Summarise this", "steps": [], "answer": "It's about **rain**."}]  # the note for Saker is hidden

    asked = client.post(f"/api/v1/chrome/tasks/{task['id']}/reply", headers=chrome, json={
        "text": "Is that right?", "tab": {"id": 5, "url": "https://other.example.com", "title": "Other"}})
    assert asked.status_code == 200, asked.text
    assert asked.json()["status"] == "pending"
    client.post(f"/work/jobs/{task['id']}/run", headers=headers)
    after = client.get(f"/api/v1/chrome/tasks/{task['id']}", headers=chrome).json()
    assert [t["user"] for t in after["turns"]] == ["Summarise this", "Is that right?"]
    assert after["turns"][-1]["answer"] == "Two sources agree." and after["answer"] == "Two sources agree."
    assert client.post(f"/api/v1/chrome/tasks/{task['id']}/reply", headers=chrome, json={"text": ""}).status_code == 422
    # Nothing is waiting for an OK, so a decision is refused.
    assert client.post(f"/api/v1/chrome/tasks/{task['id']}/decision", headers=chrome, json={"approve": True}).status_code == 409


def test_unlinking_while_the_extension_waits_says_so_instead_of_failing(client, monkeypatch):
    _, headers = _auth(client)
    code = client.post("/api/v1/chrome/code", headers=headers).json()["code"]
    token = client.post("/api/v1/chrome/pair", json={"code": code}).json()["token"]
    device_id = client.get("/api/v1/chrome/devices", headers=headers).json()["devices"][0]["id"]

    def unlink_during_the_wait(_seconds):
        client.delete(f"/api/v1/chrome/devices/{device_id}", headers=headers)

    monkeypatch.setattr(chrome_link.time, "sleep", unlink_during_the_wait)
    real_wait = chrome_link.next_command
    monkeypatch.setattr(chrome_link, "next_command", lambda db, device: real_wait(db, device, wait=0.05))
    assert client.get("/api/v1/chrome/next", headers={"X-Saker-Chrome": token}).status_code == 401
