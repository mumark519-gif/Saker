"""The live browser streams real frames and takes your mouse and keyboard, against a real Chromium."""
from __future__ import annotations

import json

import pytest
from auth_support import _auth
from test_agent_browser import pytestmark, site  # noqa: F401 - the same real Chromium and small local site


def _project(client, headers):
    return client.post("/projects", headers=headers, json={"name": "Live"}).json()["id"]


def _next(ws, want, limit=200):
    """Read messages until one matches: "frame" (binary JPEG) or a JSON type."""
    for _ in range(limit):
        message = ws.receive()
        if message.get("bytes") is not None:
            if want == "frame":
                return message["bytes"]
            continue
        body = json.loads(message["text"])
        if body.get("type") == want:
            return body
        if body.get("type") == "error":
            raise AssertionError(body["message"])
    raise AssertionError(f"no {want}")


def test_live_view_streams_frames_and_you_can_type_and_copy(client, site):  # noqa: F811
    token = _auth(client)[1]["Authorization"].split(" ", 1)[1]
    headers = {"Authorization": f"Bearer {token}"}
    project = _project(client, headers)
    with client.websocket_connect(f"/api/v1/work/projects/{project}/browser/live") as ws:  # the public address
        ws.send_json({"token": token})
        ws.send_json({"kind": "goto", "text": site + "/"})
        state = _next(ws, "state")
        while not state["url"].startswith(site):
            state = _next(ws, "state")
        frame = _next(ws, "frame")
        assert frame[:2] == b"\xff\xd8"  # a real JPEG from Chrome's screencast
        ws.send_json({"kind": "key", "key": "Tab"})  # into the email box
        ws.send_json({"kind": "type", "text": "me@bakery.test"})
        assert _next(ws, "frame")[:2] == b"\xff\xd8"  # typing changed the page, so a new frame arrived
        ws.send_json({"kind": "key", "key": "Control+a"})
        ws.send_json({"kind": "copy"})
        assert _next(ws, "copied")["text"] == "me@bakery.test"
        ws.send_json({"kind": "key", "key": "rm -rf"})
        with pytest.raises(AssertionError, match="isn't supported"):
            _next(ws, "never")


def test_live_view_needs_your_sign_in_and_your_project(client):
    token = _auth(client)[1]["Authorization"].split(" ", 1)[1]
    project = _project(client, {"Authorization": f"Bearer {token}"})
    with client.websocket_connect(f"/v1/work/projects/{project}/browser/live") as ws:
        ws.send_json({"token": "not-a-token"})
        assert ws.receive()["code"] == 4401
    stranger = _auth(client)[1]["Authorization"].split(" ", 1)[1]
    with client.websocket_connect(f"/v1/work/projects/{project}/browser/live") as ws:
        ws.send_json({"token": stranger})
        assert ws.receive()["code"] == 4404
