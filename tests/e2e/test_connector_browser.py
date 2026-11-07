"""Built connector recovery UX with controlled HTTP, not live OAuth/provider proof."""

import base64
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlparse

import pytest
from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_connector_history_approval_failure_reload_and_disconnect_retry(viewport):
    if not (DIST / "index.html").is_file():
        pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: build frontend first")
    state = {"history_failed": True, "approvals": 0, "disconnects": 0, "connected": True}
    action = {"id": "reviewed-action", "operation": "create_issue", "status": "pending_approval",
              "parameters": {"repository": "falcon/test", "title": "Reviewed issue"}, "result": None, "error": None}
    unexpected = []

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, payload, status=200):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/v1/connectors":
                self.respond({"connectors": [{"id": "github", "name": "GitHub", "description": "Source control",
                    "category": "development", "status": "available", "auth": "pat", "implementation_status": "live_pat",
                    "installed": state["connected"], "connection_status": "connected" if state["connected"] else "available",
                    "metadata": {"account_login": "fixture-owner", "verified_at": "2026-10-15T00:00:00Z"} if state["connected"] else {}}]})
            elif path == "/api/v1/connectors/github/actions":
                self.respond({"detail": "History temporarily unavailable"}, 503) if state["history_failed"] else self.respond({"actions": [action]})
            elif path in {"/api/v1/chats", "/api/v1/projects"}:
                self.respond([])
            elif path == "/api/v1/commercial/subscription":
                self.respond({"plan": "pro", "status": "active"})
            elif path.startswith("/api/"):
                unexpected.append(("GET", path))
                self.respond({"detail": "Unexpected fixture request"}, 404)
            else:
                super().do_GET()

        def do_POST(self):
            path = urlparse(self.path).path
            if path == "/api/v1/connectors/github/actions/reviewed-action/approve":
                state["approvals"] += 1
                action.update(status="failed", error="Connection changed or approval is unbound. Create and review a new action.")
                self.respond(action)
            else:
                unexpected.append(("POST", path))
                self.respond({"detail": "Unexpected fixture mutation"}, 404)

        def do_DELETE(self):
            path = urlparse(self.path).path
            if path == "/api/v1/connectors/github":
                state["disconnects"] += 1
                if state["disconnects"] == 1:
                    self.respond({"detail": "Disconnect temporarily denied"}, 403)
                else:
                    state["connected"] = False
                    self.respond({"ok": True, "connector_id": "github"})
            else:
                unexpected.append(("DELETE", path))
                self.respond({"detail": "Unexpected fixture mutation"}, 404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(DIST)))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as runtime:
            if not Path(runtime.chromium.executable_path).is_file():
                pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
            browser = runtime.chromium.launch()
            context = browser.new_context(viewport=viewport)
            payload = base64.urlsafe_b64encode(b'{"sub":"connector-ui-fixture"}').decode().rstrip("=")
            context.add_init_script(f"localStorage.setItem('falcon_token','fixture.{payload}.ui-only')")
            context.route("**/*", lambda route: route.continue_() if urlparse(route.request.url).hostname == "127.0.0.1" else route.abort())
            page = context.new_page()
            page.set_default_timeout(15000)
            page.goto(f"http://127.0.0.1:{server.server_port}/#/connectors")
            expect(page.get_by_role("alert")).to_contain_text("History temporarily unavailable")
            expect(page.get_by_text("No GitHub operations yet.", exact=True)).to_have_count(0)
            expect(page.get_by_role("button", name="Run read operation", exact=True)).to_be_disabled()
            state["history_failed"] = False
            page.get_by_role("button", name="Refresh history", exact=True).click()
            approve = page.get_by_role("button", name="Approve exact action", exact=True)
            expect(approve).to_be_enabled()
            expect(page.get_by_text('pending_approval · {"repository":"falcon/test","title":"Reviewed issue"}', exact=True)).to_be_visible()
            assert state["approvals"] == 0
            approve.click()
            expect(page.get_by_text("Connection changed or approval is unbound. Create and review a new action.", exact=True)).to_be_visible()
            expect(approve).to_have_count(0)
            assert state["approvals"] == 1
            page.reload()
            expect(page.get_by_text("Connection changed or approval is unbound. Create and review a new action.", exact=True)).to_be_visible()
            assert state["approvals"] == 1
            page.get_by_role("button", name="Disconnect", exact=True).click()
            expect(page.get_by_role("alert")).to_contain_text("Disconnect temporarily denied")
            expect(page.get_by_text("Connected as fixture-owner", exact=True)).to_be_visible()
            page.get_by_role("button", name="Disconnect", exact=True).click()
            expect(page.get_by_text("Not verified", exact=True)).to_be_visible()
            expect(page.get_by_label("Personal access token", exact=True)).to_be_visible()
            assert state["disconnects"] == 2
            assert not unexpected
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
