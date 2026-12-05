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
        request = urllib.request.Request(self.api + self.path[len("/api/v1"):], data=body, method=method)
        for name in ("Authorization", "Content-Type"):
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


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}],
                         ids=["desktop", "mobile"])
def test_cowork_then_hand_back_to_work_finishes_with_proof(stack, viewport, tmp_path):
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

        # Work | Cowork in the middle; Saker | Code app switch in the sidebar.
        expect(page.get_by_role("radio", name="Work", exact=True)).to_have_attribute("aria-checked", "true")
        expect(page.get_by_role("link", name="Code", exact=True)).to_have_attribute("href", "https://code.saker.llc")
        page.get_by_role("radio", name="Cowork").click()
        expect(page.get_by_role("radio", name="Cowork")).to_have_attribute("aria-checked", "true")

        page.get_by_label("Describe the task").fill("Compare three CRM tools for a ten person sales team")
        page.get_by_role("button", name="Plan it with me").click()

        # Cowork: Saker stops before its first substantive step.
        expect(page.get_by_text("Needs you").first).to_be_visible(timeout=15000)
        expect(page.get_by_role("button", name="Approve step")).to_be_visible()

        # Hand it back mid-run: Saker finishes on its own and proves it.
        page.get_by_role("radio", name="Work", exact=True).click()
        expect(page.get_by_text("Done and proven").first).to_be_visible(timeout=15000)
        expect(page.get_by_text("Proof of work")).to_be_visible()

        # Both themes: the account menu flips the document theme (it lives in the nav drawer on phones).
        if viewport["width"] < 820:
            page.get_by_role("button", name="Open navigation").click()
        page.locator(".fw-user").click()
        page.get_by_role("menuitemradio", name="Dark", exact=True).click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")

        # Settings opens from the account menu.
        page.goto(stack["url"] + "/#/settings/security")
        expect(page.get_by_role("heading", name="Security", level=2)).to_be_visible()
        expect(page.get_by_text("Where you're signed in")).to_be_visible()

        page.screenshot(path=str(tmp_path / "journey.png"))
        assert errors == []
        browser.close()
