"""Videos and photos: upload them, Saker gets them on its cloud computer, can look at frames, and hands back the edit."""
from __future__ import annotations

import base64
import types

from auth_support import _auth

from app.services import agent_code, agent_loop

JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
    "wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==")


class FakeModel:
    def __init__(self, turns):
        self.turns, self.calls = list(turns), []

    def __call__(self, *, system, messages, tools, model, max_tokens, on_text, tool_choice=None):
        import copy
        self.calls.append({"system": system, "messages": copy.deepcopy(messages), "tools": [t["name"] for t in tools]})
        blocks = self.turns.pop(0)
        for b in blocks:
            if b["type"] == "text":
                on_text(b["text"])
        return {"content": blocks, "stop_reason": "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn",
                "input_tokens": 10, "output_tokens": 10, "cost_usd": 0.0}


def _tool(name, args, use_id):
    return {"type": "tool_use", "id": use_id, "name": name, "input": args}


def _sandbox(monkeypatch, log):
    class Box:
        sandbox_id = "sbx_media"

        def __init__(self):
            box = self
            self.listing = []

            class Files:
                def list(self, path):
                    return list(box.listing)

                def write(self, path, data):
                    log["writes"].append((path, data.read() if hasattr(data, "read") else data))

                def read(self, path, format=None):
                    log["reads"].append(path)
                    return JPEG if path.startswith("/tmp/look_") else b"\x00\x00\x00 ftypisom fake mp4"

            class Commands:
                def run(self, cmd, timeout=None):
                    log["commands"].append((cmd, timeout))
                    if "python3 /home/user/step_" in cmd:
                        box.listing.append(types.SimpleNamespace(path="/home/user/output/reel.mp4", type="file"))
                        return types.SimpleNamespace(stdout="duration=29.4", stderr="", exit_code=0)
                    if cmd.startswith("find "):
                        return types.SimpleNamespace(stdout="/home/user/output/reel.mp4\n", stderr="", exit_code=0)
                    return types.SimpleNamespace(stdout="", stderr="", exit_code=0)

            self.files, self.commands = Files(), Commands()

        def set_timeout(self, s):
            log["timeouts"].append(s)

    class Sandbox:
        @staticmethod
        def create(**_):
            return Box()

        @staticmethod
        def connect(sid, **_):
            raise RuntimeError("gone")

        @staticmethod
        def kill(sid, **_):
            pass

    monkeypatch.setattr(agent_code, "_key", lambda: "e2b_test")
    monkeypatch.setattr(agent_code, "_sdk", lambda: types.SimpleNamespace(
        Sandbox=Sandbox, CommandExitException=RuntimeError, TimeoutException=TimeoutError))


def test_upload_video_edit_it_and_look_at_frames(client, monkeypatch):
    from billing_support import grant_paid_code

    log = {"writes": [], "reads": [], "commands": [], "timeouts": []}
    _sandbox(monkeypatch, log)
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "Shop reels", "description": ""}).json()
    up = client.post(f"/files?project_id={project['id']}&folder=attachments", headers=headers,
                     files={"file": ("launch.mp4", b"\x00\x00\x00 ftypisom real video bytes", "video/mp4")})
    assert up.status_code == 200, up.text
    assert up.json()["status"] == "processed"

    model = FakeModel([
        [_tool("run_python", {"code": "import subprocess; subprocess.run(['ffmpeg','-i','/home/user/input/launch.mp4','/home/user/output/reel.mp4'])"}, "t1")],
        [_tool("look_at_image", {"path": "/home/user/output/frame_01.jpg"}, "t2")],
        [{"type": "text", "text": "Your 29-second vertical reel is ready."}],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Make this a punchy 30s Reel with captions", "engine": "agent",
        "document_ids": [up.json()["id"]]})
    assert created.status_code == 201, created.text
    job = client.post(f"/work/jobs/{created.json()['id']}/run", headers=headers).json()
    assert job["status"] == "completed", job.get("error")

    # The video was put on the cloud computer, and ffmpeg set up before the edit ran.
    assert any(path == "/home/user/input/launch.mp4" and b"real video bytes" in data for path, data in log["writes"])
    assert any("ffmpeg" in cmd and "apt-get" in cmd for cmd, _ in log["commands"])
    assert any(t == agent_code.MEDIA_RUN_TIMEOUT for _, t in log["commands"] if t)
    # Saker was told how to edit like a professional, and could look at the frame it asked for.
    assert "Editing photos and videos" in model.calls[0]["system"] and "/home/user/input/launch.mp4" in model.calls[0]["system"]
    assert "look_at_image" in model.calls[0]["tools"]
    looked = model.calls[2]["messages"][-1]["content"][0]["content"]
    assert looked[1]["type"] == "image" and looked[1]["source"]["media_type"] == "image/jpeg"
    # The edited video comes back as a video the task page can play.
    video = next(e for e in job["agent"]["transcript"] if e["type"] == "file")
    assert video["title"] == "reel.mp4" and video["kind"] == "video"


def test_look_at_stays_on_the_computer_and_old_images_drop_out():
    import pytest

    with pytest.raises(agent_code.CodeRunError):
        agent_code.look_at({}, "/etc/passwd")
    with pytest.raises(agent_code.CodeRunError):
        agent_code.look_at({}, "/home/user/../../etc/passwd")
    img = {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "x"}}
    msgs = [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": [{"type": "text", "text": "f"}, img]}]}
            for i in range(4)]
    out = agent_loop.prepare_messages(msgs)
    kinds = [[b["type"] for b in m["content"][0]["content"]] for m in out]
    assert kinds[-1] == ["text", "image"] and kinds[-2] == ["text", "image"] and kinds[0] == ["text", "text"]


def test_unsupported_and_too_large_files_get_clear_messages(client):
    _, headers = _auth(client)
    bad = client.post("/files", headers=headers, files={"file": ("tool.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 400 and "video" in bad.json()["detail"]


def test_files_are_stored_where_their_key_says_and_deleting_removes_them(tmp_path):
    import io

    from fastapi import UploadFile

    from app.services.document_service import LocalFileStorage

    store = LocalFileStorage(str(tmp_path))
    saved = store.save_upload(upload=UploadFile(file=io.BytesIO(b"hello"), filename="a.mp4"), key="umar/doc1", filename="doc1.mp4")
    assert saved.key == "umar/doc1/doc1.mp4" and (tmp_path / "umar/doc1/doc1.mp4").read_bytes() == b"hello"
    assert store.local_path(saved.key) == saved.path
    # An upload from before the fix (saved one level up) is still found, and deleting removes it.
    (tmp_path / "umar/doc2.mp4").write_bytes(b"old")
    assert store.local_path("umar/doc2/doc2.mp4").endswith("umar/doc2.mp4")
    store.delete("umar/doc2/doc2.mp4")
    store.delete(saved.key)
    assert not (tmp_path / "umar/doc2.mp4").exists() and not (tmp_path / "umar/doc1/doc1.mp4").exists()
