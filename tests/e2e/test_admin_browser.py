"""Built admin navigation with controlled HTTP responses, not live admin acceptance."""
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
def test_admin_route_denial_retry_reload_and_more_navigation(viewport):
    if not (DIST / "index.html").is_file():
        pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: build frontend first")
    state = {"allowed": False, "requests": 0}
    unexpected = []
    responses = {
        "/api/v1/chats": [], "/api/v1/projects": [],
        "/api/v1/commercial/subscription": {"plan": "free", "status": "active"},
    }

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/v1/admin/overview":
                state["requests"] += 1
                payload = {"users": 7} if state["allowed"] else {"detail": "Platform administrator permission required"}
                status = 200 if state["allowed"] else 403
            elif path in responses:
                payload, status = responses[path], 200
            elif path.startswith("/api/"):
                unexpected.append(path)
                self.send_error(404)
                return
            else:
                super().do_GET()
                return
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(DIST)))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as runtime:
            if not Path(runtime.chromium.executable_path).is_file():
                pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
            browser = runtime.chromium.launch()
            context = browser.new_context(viewport=viewport)
            payload = base64.urlsafe_b64encode(b'{"sub":"admin-ui-fixture"}').decode().rstrip("=")
            context.add_init_script(f"localStorage.setItem('falcon_token','fixture.{payload}.ui-only')")
            context.route("**/*", lambda route: route.continue_() if urlparse(route.request.url).hostname == "127.0.0.1" else route.abort())
            page = context.new_page()
            page.set_default_timeout(15000)
            page.goto(f"http://127.0.0.1:{server.server_port}/#/admin")
            expect(page.locator(".workspace-error")).to_contain_text("Platform administrator permission required")
            expect(page.locator(".control-grid")).to_contain_text("Not verified")
            expect(page.locator(".control-content").get_by_role("button", name="Refresh", exact=True)).to_be_enabled()
            assert state["requests"] == 1
            state["allowed"] = True
            page.get_by_role("button", name="Refresh", exact=True).click()
            expect(page.locator(".control-grid")).to_contain_text("Authorized")
            assert state["requests"] == 2
            page.reload()
            expect(page.locator(".control-grid")).to_contain_text("Authorized")
            assert state["requests"] == 3
            if page.get_by_role("button", name="Open sidebar").is_visible():
                page.get_by_role("button", name="Open sidebar").click()
            more = page.get_by_role("button", name="More", exact=True)
            if more.get_attribute("aria-expanded") != "true":
                more.click()
            expect(page.get_by_role("button", name="Platform administration", exact=True)).to_be_visible()
            assert not unexpected
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
