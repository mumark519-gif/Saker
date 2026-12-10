"""Saker Work uses folders on the person's own computer (Saker Connect): reads freely, changes only with an OK."""
from __future__ import annotations

from auth_support import _auth
from test_agent_loop import FakeModel, _start, _text, _tool

from app.services import agent_computer, agent_loop


def test_reads_freely_and_waits_for_ok_before_running_on_their_computer(client, monkeypatch):
    monkeypatch.setattr(agent_computer, "enabled", lambda: True)
    monkeypatch.setattr(agent_computer, "_email", lambda db, username: "ali@example.com")
    monkeypatch.setattr(agent_computer, "folders", lambda db, username: [
        {"id": "f-123", "name": "shop", "path": "/Users/ali/shop", "online": True}])
    calls = []

    def fake_call(db, username, folder, op, args):
        calls.append((folder, op, args))
        if op == "read":
            return {"content": '{"scripts": {"test": "vitest"}}'}
        return {"stdout": "Tests 14 passed", "stderr": "", "exit_code": 0}

    monkeypatch.setattr(agent_computer, "call", fake_call)
    model = FakeModel([
        [_tool("my_computer", {"action": "folders"}, "t1")],
        [_tool("my_computer", {"action": "read", "folder": "f-123", "path": "package.json"}, "t2")],
        [_tool("my_computer", {"action": "run", "folder": "f-123", "command": "npm test"}, "t3")],
        [_text("All 14 tests pass on your computer.")],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    job = _start(client, headers, "Run the tests in my shop folder")
    assert "my_computer" in model.calls[0]["tools"]
    assert "shop (folder=f-123" in model.calls[1]["messages"][-1]["content"][0]["content"]
    assert job["status"] == "waiting_approval" and [c[1] for c in calls] == ["read"]  # nothing ran yet
    approval = job["agent"]["transcript"][-1]
    assert approval["label"] == "Run a command on your computer" and approval["params"]["command"] == "npm test"

    done = client.post(f"/work/jobs/{job['id']}/agent/decision", headers=headers, json={"approve": True}).json()
    assert done["status"] == "completed", done.get("error")
    assert calls[-1] == ("f-123", "exec", {"command": "npm test", "timeout": 240})
    assert "Tests 14 passed" in model.calls[3]["messages"][-1]["content"][0]["content"]


def test_no_folder_connected_explains_how():
    text, shown = None, None
    import types

    db = types.SimpleNamespace()
    original = agent_computer.folders
    try:
        agent_computer.folders = lambda db, username: []
        text, shown = agent_computer.run(db, "ali", {"action": "folders"})
    finally:
        agent_computer.folders = original
    assert "Saker Connect" in text and shown["summary"] == "No folder connected"
