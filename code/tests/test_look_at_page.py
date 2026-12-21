"""Saker Code looks at the app it builds in a real browser: screenshot, page text, console errors, failed requests.

The cloud computer here runs commands on this machine, so the real browser script renders a real page."""

import base64
import http.server
import subprocess
import threading
import types
import uuid

import pytest
from app.agent.tools import execute_tool, tool_specs
from app.services import cloud_box

pytest.importorskip("playwright.sync_api")


def _chromium_ready() -> bool:
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


_needs_browser = pytest.mark.skipif(not _chromium_ready(), reason="BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")

PAGE = b"""<html><head><title>Shop checkout</title></head><body><h1>Checkout</h1><p>Total: $42</p>
<img src="/missing.png"><script>console.error("Cannot read properties of undefined (reading 'price')")</script></body></html>"""


LATE_PAGE = b"""<html><head><title>Orders</title></head><body><p id="o">Loading...</p>
<script>setTimeout(() => { document.getElementById("o").textContent = "3 orders, total $42"; }, 1500)</script></body></html>"""


class App(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/missing"):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(LATE_PAGE if self.path.startswith("/orders") else PAGE)


class LocalBox:
    """Stands in for the E2B computer: files and commands on this machine."""

    def __init__(self):
        self.files = types.SimpleNamespace(write=self._write, read=self._read)
        self.commands = types.SimpleNamespace(run=self._run)
        self.ran = []

    def _write(self, path, data):
        with open(path, "wb" if isinstance(data, bytes) else "w") as fh:
            fh.write(data)

    def _read(self, path, format=None):
        with open(path, "rb") as fh:
            return fh.read()

    def _run(self, cmd, timeout=None, cwd=None):
        self.ran.append(cmd)
        done = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        out = types.SimpleNamespace(stdout=done.stdout, stderr=done.stderr, exit_code=done.returncode)
        if done.returncode:
            raise RuntimeError(done.stderr)
        return out


@pytest.fixture()
def app_port(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    box = LocalBox()
    monkeypatch.setattr(cloud_box, "enabled", lambda: True)
    monkeypatch.setattr(cloud_box, "_open", lambda pid, create=True: (box, {"browser_ready": True}))
    monkeypatch.setattr(cloud_box, "_sdk", lambda: types.SimpleNamespace(CommandExitException=RuntimeError, TimeoutException=TimeoutError))
    from app.services import page_look
    monkeypatch.setattr(page_look, "available", lambda: False)  # these run the browser on the cloud computer
    yield server.server_address[1]
    server.shutdown()


@_needs_browser
def test_saker_code_sees_its_app_and_the_errors(app_port):
    assert "look_at_page" in [t["name"] for t in tool_specs()]
    out = execute_tool(uuid.uuid4(), "look_at_page", {"port": app_port, "path": "/checkout"})
    assert out["ok"] and out["title"] == "Shop checkout" and "Total: $42" in out["text"]
    assert any("reading 'price'" in line for line in out["console"])
    assert any("404" in line and "missing.png" in line for line in out["failed_requests"])
    image = base64.b64decode(out["_image"]["data"])
    assert image[:2] == b"\xff\xd8" and len(image) > 2000
    phone = execute_tool(uuid.uuid4(), "look_at_page", {"port": app_port, "mobile": True})
    assert phone["viewport"] == "phone"


@_needs_browser
def test_on_the_server_the_app_is_reached_at_its_preview_address(app_port, monkeypatch):
    """The fast path: the Saker Code server's own browser opens the app's preview address."""
    from app.services import page_look

    monkeypatch.setattr(page_look, "available", lambda: True)
    box = cloud_box._open(None)[0]
    box.get_host = lambda port: f"127.0.0.1:{port}"
    real_look = page_look.look
    monkeypatch.setattr(page_look, "look", lambda url, **k: real_look(url.replace("https://", "http://"), check=lambda u: u.startswith("http://127.0.0.1"), **k))
    out = execute_tool(uuid.uuid4(), "look_at_page", {"port": app_port, "path": "/checkout"})
    assert out["ok"] and out["title"] == "Shop checkout" and out["url"] == f"http://localhost:{app_port}/checkout"
    assert any("reading 'price'" in line for line in out["console"]) and out["_image"]["data"]
    # Requests to private addresses are blocked unless allowed.
    with pytest.raises(page_look.LookError):
        real_look(f"http://127.0.0.1:{app_port}/")


@_needs_browser
def test_only_public_addresses_and_clear_errors(app_port):
    blocked = execute_tool(uuid.uuid4(), "look_at_page", {"url": "http://169.254.169.254/latest/meta-data"})
    assert blocked["ok"] is False
    nothing = execute_tool(uuid.uuid4(), "look_at_page", {"port": 1})
    assert nothing["ok"] is False and "Start it in the background" in nothing["error"]


def test_the_screenshot_reaches_the_model_and_the_task_view(auth_client, monkeypatch):
    import asyncio

    from app.agent import engine
    from app.ai.adapters import CompletionResult
    from app.db import SessionLocal
    from app.models import (
        AgentEvent,
        AgentSurface,
        AgentTask,
        AgentTaskStatus,
        Project,
        User,
    )
    from app.services.files import ensure_seed_files

    jpeg = base64.b64encode(b"\xff\xd8" + b"0" * 64).decode()
    monkeypatch.setattr(cloud_box, "enabled", lambda: True)
    monkeypatch.setattr(cloud_box, "look_at_page", lambda *a, **k: {"ok": True, "url": "http://localhost:5173/", "title": "Shop",
                                                                   "viewport": "desktop", "console": [], "_image": {"media_type": "image/jpeg", "data": jpeg}})
    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="Looks", description="")
        db.add(project)
        db.commit()
        ensure_seed_files(project.id, "Looks")
        task = AgentTask(user_id=user.id, project_id=project.id, surface=AgentSurface.agent, goal="Check the home page",
                         status=AgentTaskStatus.queued, model_id="anthropic:claude-sonnet-5-6", context={"mode": "agent"}, cloud=True)
        db.add(task)
        db.commit()
        task_id = task.id
    replies = iter([
        CompletionResult(text="", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic",
                         tool_calls=[{"name": "look_at_page", "args": {"port": 5173}}]),
        CompletionResult(text="The home page looks right.", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic"),
    ])
    sent = []

    async def fake_complete(model_id, messages, tools=None):
        sent.append([dict(m) for m in messages])
        return next(replies)

    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id, approve_dangerous=False))
        assert done.status == AgentTaskStatus.completed, done.error
        kinds = [e.kind for e in db.query(AgentEvent).filter(AgentEvent.task_id == task_id).all()]
        assert "screenshot" in kinds
    last = sent[1][-1]
    assert last["images"][0]["data"] == jpeg and jpeg not in last["content"]


@_needs_browser
def test_it_waits_for_text_that_shows_after_the_page_loads(app_port):
    before = execute_tool(uuid.uuid4(), "look_at_page", {"port": app_port, "path": "/orders"})
    assert before["ok"] and "Loading..." in before["text"]  # without waiting, the data isn't there yet
    after = execute_tool(uuid.uuid4(), "look_at_page", {"port": app_port, "path": "/orders", "wait_for": "total $42"})
    assert after["ok"] and "3 orders, total $42" in after["text"] and after["waited_for"]["found"] is True
    missing = execute_tool(uuid.uuid4(), "look_at_page", {"port": app_port, "path": "/orders", "wait_for": "Refunded"})
    assert missing["ok"] and missing["waited_for"]["found"] is False and "never showed" in missing["note"]
