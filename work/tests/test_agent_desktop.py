"""Saker's own desktop: the computer tool drives it with mouse and keyboard and sees every result."""
from __future__ import annotations

import io
import sys
import types

import pytest
from auth_support import _auth
from test_agent_loop import FakeModel, _start, _text, _tool

from app.services import agent_desktop, agent_loop


class FakeDesktop:
    made: list["FakeDesktop"] = []

    def __init__(self):
        self.sandbox_id = f"desk{len(FakeDesktop.made)}"
        self.calls: list[tuple] = []
        self.stream = types.SimpleNamespace(start=lambda require_auth=False: self.calls.append(("stream", require_auth)),
                                            get_auth_key=lambda: "secret-key",
                                            get_url=lambda auth_key=None, resize=None: f"https://6080-{self.sandbox_id}.e2b.app/vnc.html?password={auth_key}")
        self.commands = types.SimpleNamespace(run=lambda cmd, background=False: self.calls.append(("run", cmd)))
        FakeDesktop.made.append(self)

    @classmethod
    def create(cls, **kw):
        assert kw["resolution"] == (1280, 800) and kw["timeout"] > 0
        return cls()

    @classmethod
    def connect(cls, sandbox_id, **kw):
        found = [d for d in cls.made if d.sandbox_id == sandbox_id]
        if not found:
            raise RuntimeError("gone")
        return found[0]

    def set_timeout(self, seconds):
        self.calls.append(("timeout", seconds))

    def screenshot(self):
        from PIL import Image

        out = io.BytesIO()
        Image.new("RGB", (1280, 800), "white").save(out, "PNG")
        return out.getvalue()

    def __getattr__(self, name):
        if name in {"left_click", "double_click", "right_click", "move_mouse", "drag", "write", "press", "scroll"}:
            return lambda *a, **k: self.calls.append((name, a))
        raise AttributeError(name)


@pytest.fixture()
def desktop(monkeypatch):
    FakeDesktop.made = []
    monkeypatch.setitem(sys.modules, "e2b_desktop", types.SimpleNamespace(Sandbox=FakeDesktop))
    import dataclasses

    monkeypatch.setattr(agent_desktop, "settings", dataclasses.replace(agent_desktop.settings, e2b_api_key="e2b-test"))
    monkeypatch.setattr(agent_desktop.time, "sleep", lambda s: None)
    return FakeDesktop


def test_the_desktop_is_driven_and_every_action_shows_the_screen(desktop):
    agent: dict = {}
    text, shown = agent_desktop.act(agent, {"action": "open", "app": "spreadsheet"})
    box = desktop.made[0]
    assert ("stream", True) in box.calls and ("run", "libreoffice --calc >/dev/null 2>&1 &") in box.calls
    assert shown["image"]["media_type"] == "image/jpeg" and "screen now" in text
    agent_desktop.act(agent, {"action": "click", "coordinate": [100, 200]})
    agent_desktop.act(agent, {"action": "type", "text": "Flour"})
    agent_desktop.act(agent, {"action": "key", "keys": "ctrl s"})
    assert ("left_click", (100, 200)) in box.calls and ("press", (["ctrl", "s"],)) in box.calls
    assert len(desktop.made) == 1  # the same desktop for the whole task
    assert agent_desktop.view_url(agent).endswith("password=secret-key")
    for bad in ({"action": "click", "coordinate": [5000, 1]}, {"action": "key", "keys": "ctrl; rm -rf /"},
                {"action": "open", "app": "anything --evil"}, {"action": "explode"}):
        with pytest.raises(agent_desktop.DesktopError):
            agent_desktop.act(agent, bad)


def test_saker_uses_its_computer_in_a_task_and_only_the_owner_sees_it(client, desktop, monkeypatch):
    model = FakeModel([[_tool("computer", {"action": "open", "app": "text editor"})],
                       [_tool("computer", {"action": "type", "text": "Hello"})], [_text("Typed it in the editor.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    job = _start(client, headers, "Open a text editor and type Hello")
    assert job["status"] == "completed", job.get("error")
    assert "computer" in model.calls[0]["tools"] and "Linux desktop" in model.calls[0]["system"]
    result = model.calls[1]["messages"][-1]["content"][0]["content"]
    assert result[1]["type"] == "image"  # the model sees the screen
    assert len(desktop.made) == 1 and job["agent"]["desktop"].startswith("https://6080-desk0.e2b.app/")
    stranger = _auth(client)[1]
    assert client.get(f"/work/jobs/{job['id']}", headers=stranger).status_code == 404


def test_no_desktop_tool_without_e2b(client, monkeypatch):
    import dataclasses

    monkeypatch.setattr(agent_desktop, "settings", dataclasses.replace(agent_desktop.settings, e2b_api_key=None))
    model = FakeModel([[_text("Hi.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    _start(client, headers, "hello")
    assert "computer" not in model.calls[0]["tools"]
