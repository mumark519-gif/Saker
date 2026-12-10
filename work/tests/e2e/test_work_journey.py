"""Real-browser journey through the built Saker Work app against the real API.

The FastAPI app runs in-process (test database, deterministic planner, no
model or provider calls). A small static server serves frontend/dist and
forwards /api/v1/* to the API exactly like the production nginx config.
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.main import app
from app.services import work_core

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _verified_plan(goal, *_args, **_kwargs):
    from app.intelligence.planning import ExecutionPlan, PlanStep

    steps = [
        PlanStep(id="ctx", action="Collect what you asked for", kind="context"),
        PlanStep(id="think", action="Compare the options", kind="reasoning", depends_on=["ctx"]),
        PlanStep(id="check", action="Check every claim against the evidence", kind="verification",
                 depends_on=["think"], success_criteria=["prior work has observations"]),
        PlanStep(id="write", action="Write the result", kind="synthesis", depends_on=["check"],
                 success_criteria=["verified completion report exists"]),
    ]
    return ExecutionPlan(id="e2e", goal=goal, steps=steps, success_criteria=["verified"])


class _Proxy(SimpleHTTPRequestHandler):
    api = ""

    def log_message(self, *args):
        pass

    def _forward(self, method: str):
        if not self.path.startswith("/api/v1/"):
            return super().do_GET() if method == "GET" else self.send_error(405)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        # Exactly like production nginx: the API sees /v1/... paths.
        request = urllib.request.Request(self.api + self.path[len("/api"):], data=body, method=method)
        for name in ("Authorization", "Content-Type", "X-Saker-Chrome"):
            if self.headers.get(name):
                request.add_header(name, self.headers[name])
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status, payload, kind = response.status, response.read(), response.headers.get("Content-Type", "")
        except urllib.error.HTTPError as error:
            status, payload, kind = error.code, error.read(), error.headers.get("Content-Type", "")
        self.send_response(status)
        self.send_header("Content-Type", kind or "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self._forward("GET")

    def do_POST(self):
        self._forward("POST")

    def do_PUT(self):
        self._forward("PUT")

    def do_DELETE(self):
        self._forward("DELETE")

    def do_PATCH(self):
        self._forward("PATCH")


@pytest.fixture
def stack(client, monkeypatch):
    if not (DIST / "index.html").is_file():
        pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: build frontend first")
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    from auth_support import _auth
    from billing_support import grant_paid_code

    username, headers = _auth(client)
    grant_paid_code(client, headers)
    token = headers["Authorization"].split(" ", 1)[1]

    api_port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    handler = type("Proxy", (_Proxy,), {"api": f"http://127.0.0.1:{api_port}"})
    web = ThreadingHTTPServer(("127.0.0.1", 0), partial(handler, directory=str(DIST)))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{web.server_address[1]}", "token": token}
    web.shutdown()
    server.should_exit = True


class _Model:
    """Plays the model: saves a file (which waits for approval in "Ask first"), then answers."""

    def __init__(self):
        self.turn = 0

    def __call__(self, *, system, messages, tools, model, max_tokens, on_text, tool_choice=None):
        self.turn += 1
        if self.turn == 1:
            block = {"type": "tool_use", "id": "w1", "name": "write_file",
                     "input": {"path": "crm-comparison.md", "content": "# CRM tools for a ten person team"}}
        else:
            block = {"type": "text", "text": "Saved crm-comparison.md with the three CRM tools compared."}
            on_text(block["text"])
        return {"content": [block], "stop_reason": "tool_use" if block["type"] == "tool_use" else "end_turn",
                "input_tokens": 10, "output_tokens": 10, "cost_usd": 0.0}


@pytest.fixture
def worker(monkeypatch):
    """The background worker that picks up tasks, as in production."""
    from app.database import SessionLocal
    from app.services import agent_loop

    monkeypatch.setattr(agent_loop, "call_model", _Model())
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                with SessionLocal() as db:
                    agent_loop.process_next(db)
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.3)

    threading.Thread(target=loop, daemon=True).start()
    yield
    stop.set()


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}],
                         ids=["desktop", "mobile"])
def test_ask_first_task_approve_and_finish(stack, worker, viewport, tmp_path):
    with sync_playwright() as runtime:
        local_chrome = os.getenv("E2E_CHROME_PATH")  # optional, for machines without Playwright's Chromium
        if not local_chrome and not Path(runtime.chromium.executable_path).is_file():
            pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
        browser = runtime.chromium.launch(**({"executable_path": local_chrome, "args": ["--no-sandbox"]} if local_chrome else {}))
        context = browser.new_context(viewport=viewport)
        context.add_init_script(
            f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); localStorage.setItem('saker_theme', 'light');")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(stack["url"] + "/")

        # The Saker | Code app switch in the sidebar (in the drawer on phones).
        if viewport["width"] < 820:
            page.get_by_role("button", name="Open navigation").click()
        expect(page.get_by_role("link", name="Code", exact=True)).to_have_attribute("href", "https://code.saker.llc")
        if viewport["width"] < 820:
            page.keyboard.press("Escape")

        # "Ask first" from the message bar: Saker checks before every change.
        page.get_by_role("button", name="On its own", exact=True).click()
        page.get_by_role("menuitemradio", name="Ask first").click()
        expect(page.get_by_role("button", name="Ask first", exact=True)).to_be_visible()

        page.get_by_label("Describe the task").fill("Compare three CRM tools for a ten person sales team")
        page.get_by_role("button", name="Start").click()

        # Saker stops for approval before saving, then finishes once approved.
        expect(page.get_by_role("button", name="Approve")).to_be_visible(timeout=20000)
        expect(page.get_by_text("crm-comparison.md").first).to_be_visible()
        page.get_by_role("button", name="Approve").click()
        expect(page.get_by_text("Saved crm-comparison.md with the three CRM tools compared.")).to_be_visible(timeout=20000)

        # Both themes: the account menu flips the document theme (it lives in the nav drawer on phones).
        if viewport["width"] < 820:
            page.get_by_role("button", name="Open navigation").click()
        page.locator(".fw-user").click()
        page.get_by_role("menuitemradio", name="Dark", exact=True).click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")

        # Settings.
        page.goto(stack["url"] + "/#/settings/security")
        expect(page.get_by_role("heading", name="Security", level=2)).to_be_visible()
        expect(page.get_by_text("Where you're signed in")).to_be_visible()

        page.screenshot(path=str(tmp_path / "journey.png"))
        assert errors == []
        browser.close()
