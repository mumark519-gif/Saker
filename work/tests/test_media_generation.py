"""Saker makes images and videos (where it goes beyond Claude): tools, inputs by name, usage, plain errors."""
from __future__ import annotations

import base64
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from auth_support import _auth
from test_agent_loop import FakeModel, _start, _text, _tool

from app.services import agent_loop, media_generation

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setattr(media_generation, "settings", replace(media_generation.settings, openai_api_key="sk-test", google_api_key="g-test"))


@pytest.fixture
def openai_images(monkeypatch, keys):
    calls = []

    class Images:
        def generate(self, **kw):
            calls.append(("generate", kw))
            return SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(PNG).decode())])

        def edit(self, **kw):
            calls.append(("edit", kw))
            return SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(PNG).decode())])

    class Client:
        def __init__(self, **_kw):
            self.images = Images()

    import openai
    monkeypatch.setattr(openai, "OpenAI", Client)
    return calls


def test_images_are_made_then_edited_by_name_and_count_toward_the_plan(client, monkeypatch, openai_images):
    _, headers = _auth(client)
    model = FakeModel([
        [_tool("create_image", {"prompt": "A teal falcon logo, flat", "transparent": True, "name": "logo"}, "i1")],
        [_tool("create_image", {"prompt": "Put this logo on a coffee cup", "edit": ["logo.png"], "shape": "landscape"}, "i2")],
        [_tool("create_image", {"prompt": "Retouch", "edit": ["missing.jpg"]}, "i3")],
        [_text("Here are your logo and the mockup.")],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = _start(client, headers, "Make me a logo and a coffee cup mockup")
    assert job["status"] == "completed", job.get("error")
    names = [t["name"] for t in model.calls[0]["tools"]] if isinstance(model.calls[0]["tools"][0], dict) else model.calls[0]["tools"]
    assert "create_image" in names and "create_video" in names

    kind, first = openai_images[0]
    assert kind == "generate" and first["model"] == media_generation.IMAGE_MODEL and first["background"] == "transparent"
    kind, second = openai_images[1]
    assert kind == "edit" and second["size"] == "1536x1024" and second["image"][0] == "logo.png"
    files = [a["title"] for a in job["artifacts"]] if "artifacts" in job else [a["title"] for a in job.get("artifacts_json", [])]
    assert "logo.png" in files and any(f.startswith("put-this-logo") for f in files)
    # The missing file came back to the model as a plain message listing what it can use.
    third = model.calls[3]["messages"][-1]["content"][0]["content"]
    assert "There's no file called missing.jpg" in third and "logo.png" in third


def test_videos_are_made_from_text_or_a_photo(client, monkeypatch, openai_images):
    _, headers = _auth(client)
    posts, gets = [], []

    def fake_request(method, url, **kw):
        if method == "POST":
            posts.append(kw["json"])
            body = {"steps": [{"type": "model_output", "content": [
                {"type": "video", "mime_type": "video/mp4", "uri": "https://generativelanguage.googleapis.com/v1beta/files/v1"}]}],
                "status": "completed"}
            return SimpleNamespace(ok=True, status_code=200, headers={"content-type": "application/json"}, json=lambda: body)
        gets.append(url)
        if url.endswith(":download"):
            return SimpleNamespace(ok=True, status_code=200, content=b"\x00\x00\x00 ftypmp4 fake video")
        return SimpleNamespace(ok=True, status_code=200, json=lambda: {"state": "ACTIVE"})

    monkeypatch.setattr(media_generation.requests, "request", fake_request)
    model = FakeModel([
        [_tool("create_image", {"prompt": "A sneaker on white", "name": "shoe"}, "i1")],
        [_tool("create_video", {"prompt": "The sneaker spins, studio light", "start_from": "shoe.png",
                                "shape": "portrait", "quality": "1080p", "name": "shoe-spin"}, "v1")],
        [_text("Your product clip is ready.")],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = _start(client, headers, "Make a vertical product clip of a sneaker")
    assert job["status"] == "completed", job.get("error")
    body = posts[0]
    assert body["model"] == media_generation.VIDEO_MODEL and body["background"] is False
    assert body["response_format"] == {"type": "video", "aspect_ratio": "9:16", "resolution": "1080p", "delivery": "uri"}
    assert body["input"][0]["type"] == "image" and body["input"][-1] == {"type": "text", "text": "The sneaker spins, studio light"}
    assert gets[-1].endswith(":download")
    from app.database import SessionLocal
    from app.models import WorkJob
    with SessionLocal() as db:
        row = db.get(WorkJob, job["id"])
        titles = [a["title"] for a in row.artifacts_json]
        assert "shoe-spin.mp4" in titles
        assert row.consumed_json["media_cost_usd"] == pytest.approx(media_generation.IMAGE_COST_USD + media_generation.VIDEO_COST_USD["1080p"])


def test_without_keys_the_tools_are_hidden(client, monkeypatch):
    monkeypatch.setattr(media_generation, "settings", replace(media_generation.settings, openai_api_key=None, google_api_key=None))
    _, headers = _auth(client)
    model = FakeModel([[_text("ok")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _start(client, headers, "hello")
    names = json.dumps(model.calls[0]["tools"])
    assert "create_image" not in names and "create_video" not in names
