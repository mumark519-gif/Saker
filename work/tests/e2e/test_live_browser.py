"""Saker's browser, used by a person: open it from the project page, go to a site, sign in by clicking and typing,
and the sign-in is kept for Saker. Real frontend, real API, real Chromium for both the app and Saker's browser."""
from __future__ import annotations

import http.server
import json
import os
import threading
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_work_journey import stack  # noqa: F401 - fixture

from app.services import agent_browser

SIGNED: list[str] = []
LOGIN = b"""<html><title>Sign in - Rise Admin</title><body style="font-family:Arial;padding:40px"><h1>Sign in</h1>
<form method=post action=/login><input id=pw name=password type=password placeholder=Password style="font-size:22px;width:400px;padding:10px">
<button style="font-size:22px">Sign in</button></form></body></html>"""


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        signed = "rise=ok" in (self.headers.get("Cookie") or "")
        self.send_response(200 if signed or self.path.startswith("/login") else 302)
        if not signed and not self.path.startswith("/login"):
            self.send_header("Location", "/login")
            self.end_headers()
            return
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html><title>Dashboard - Rise Admin</title><body><h1>Welcome back</h1></body></html>" if signed else LOGIN)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        SIGNED.append(body)
        self.send_response(302)
        self.send_header("Location", "/admin")
        self.send_header("Set-Cookie", "rise=ok; Path=/; Max-Age=86400")
        self.end_headers()


def test_sign_in_yourself_from_the_project_page(stack, monkeypatch, tmp_path):  # noqa: F811
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(agent_browser, "safe_url", lambda url: url if url.startswith(site) or url.startswith("about:") else (_ for _ in ()).throw(agent_browser.BrowserError("Only public addresses")))
    try:
        with sync_playwright() as runtime:
            local_chrome = os.getenv("E2E_CHROME_PATH")
            if not local_chrome and not Path(runtime.chromium.executable_path).is_file():
                pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
            browser = runtime.chromium.launch()
            page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
            page.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])});")
            page.goto(stack["url"] + "/#/projects")
            # Projects is a grid of cards; Saker's browser is on a project's own page.
            page.locator(".sk-project-card").first.click()
            page.get_by_role("button", name="Open the browser").click()
            dialog = page.get_by_role("dialog", name="Saker's browser for")
            expect(dialog).to_be_visible()
            address = dialog.get_by_label("Address or search")
            address.fill(f"{site}/admin")
            address.press("Enter")
            expect(address).to_have_value(f"{site}/login", timeout=20000)
            shot = dialog.locator(".sk-live-view img")
            expect(shot).to_be_visible()
            # Click the password box on the picture (it sits near the top left), type, press Enter.
            box = shot.bounding_box()
            scale = box["width"] / 1280
            shot.click(position={"x": 260 * scale, "y": 133 * scale})
            page.keyboard.type("hunter2!")
            page.wait_for_timeout(600)
            page.keyboard.press("Enter")
            expect(address).to_have_value(f"{site}/admin", timeout=20000)
            assert SIGNED and "hunter2%21" in SIGNED[-1]
            page.screenshot(path=str(tmp_path / "signed-in.png"))
            dialog.get_by_role("button", name="Done").click()
            expect(page.get_by_text("Saker's browser is signed in to")).to_be_visible()
            expect(page.get_by_text("127.0.0.1")).to_be_visible()
            browser.close()
    finally:
        for key in list(agent_browser._tabs):
            agent_browser._close_here(key)
        server.shutdown()
