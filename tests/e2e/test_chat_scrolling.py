"""Real built React UI with controlled local HTTP fixtures, not live-provider acceptance."""
import base64
import json
import shutil
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlparse

import pytest
from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
VIEWPORTS = [{"width": 1280, "height": 900}, {"width": 1024, "height": 768},
             {"width": 768, "height": 1024}, {"width": 390, "height": 844}]


@pytest.fixture(scope="module")
def chat_build_snapshot(tmp_path_factory):
    if not (DIST / "index.html").is_file():
        pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: run the frontend production build first")
    # Serve one immutable build for this run; a concurrent Vite build may empty
    # the shared dist directory but must not change the artifact under test.
    snapshot = tmp_path_factory.mktemp("chat-built-ui") / "dist"
    shutil.copytree(DIST, snapshot)
    assert (snapshot / "index.html").is_file()
    return snapshot


@pytest.mark.parametrize("viewport", VIEWPORTS, ids=["desktop", "laptop", "tablet", "mobile"])
def test_reader_position_survives_stream_and_latest_resumes(viewport, tmp_path, chat_build_snapshot):
    unexpected = []
    stream_requests = []
    formatting_requests = []
    continue_stream = Event()
    sources = [{"url": "https://example.com/captured-source", "title": "Captured source",
                "content": "Controlled excerpt, not a verified current claim.",
                "retrieved_at": "2026-10-16T10:00:00+00:00"}]
    messages = [{"id": index, "role": "assistant", "message":
                 f"Controlled UI history {index}. " + "Reader position fixture. " * 45}
                for index in range(32)]
    messages[-1]["sources"] = sources
    responses = {
        "/api/v1/chats": [{"id": 1, "title": "Scroll fixture", "project_id": None}],
        "/api/v1/projects": [],
        "/api/v1/commercial/subscription": {"plan": "free", "status": "active"},
        "/api/v1/chat/1": messages,
        "/api/v1/chat/1/context": {"finance_symbol": None, "news_story_id": None},
        "/api/v1/chat/1/work": {"jobs": [], "has_more": False, "next_offset": None},
    }

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never log request headers or the fixture bearer token.

        def do_GET(self):
            path = urlparse(self.path).path
            if "/ResponseContent-" in path:
                formatting_requests.append(path)
            if path in responses:
                body = json.dumps(responses[path]).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path.startswith("/api/"):
                unexpected.append(path)
                self.send_error(404)
            else:
                super().do_GET()

        def do_POST(self):
            path = urlparse(self.path).path
            if path != "/api/v1/chat-stream":
                unexpected.append(path)
                self.send_error(404)
                return
            request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            stream_requests.append(request)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                self.wfile.write(("__SOURCES__" + json.dumps(sources) + "\n").encode())
                self.wfile.flush()
                for index in range(24):
                    self.wfile.write((f"Controlled stream {index}. " + "Paced UI fixture. " * 18 + "\n\n").encode())
                    self.wfile.flush()
                    if index == 4 and len(stream_requests) == 1:
                        # Hold a real open stream while the test verifies active
                        # controls; slow rendering must not race a fixed finish.
                        if not continue_stream.wait(timeout=15):
                            return
                    time.sleep(0.15)
                self.wfile.write(b"Controlled stream DONE")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(chat_build_snapshot)))
    serving = Thread(target=server.serve_forever, daemon=True)
    serving.start()
    try:
        with sync_playwright() as runtime:
            if not Path(runtime.chromium.executable_path).is_file():
                pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
            browser = runtime.chromium.launch()
            context = browser.new_context(viewport=viewport)
            # Unsigned fixture identity accepted only by this controlled HTTP server.
            payload = base64.urlsafe_b64encode(b'{"sub":"ui-fixture"}').decode().rstrip("=")
            context.add_init_script(f"localStorage.setItem('falcon_token', 'fixture.{payload}.ui-only')")
            context.route("**/*", lambda route: route.continue_()
                          if urlparse(route.request.url).hostname == "127.0.0.1" else route.abort())
            page = context.new_page()
            page.set_default_timeout(15000)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            assert formatting_requests == [], "Empty Chat must not eagerly load response formatting"
            if page.get_by_role("button", name="Open navigation").is_visible():
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Scroll fixture", exact=True).click()
            expect(page.locator(".message-list .message-block")).to_have_count(32)
            expect(page.locator(".response-content")).to_have_count(32)
            expect(page.locator(".chat-sources")).to_have_count(1)
            disclosure = page.locator(".chat-sources summary")
            disclosure.focus()
            disclosure.press("Enter")
            expect(page.locator(".chat-sources a")).to_have_attribute("href", sources[0]["url"])
            expect(page.locator(".chat-sources time")).to_have_attribute("datetime", sources[0]["retrieved_at"])
            expect(page.locator(".chat-sources")).to_contain_text("not independent verification")
            page.screenshot(path=str(tmp_path / "source-disclosure.png"))
            disclosure.press("Enter")
            assert formatting_requests, "Existing messages must load the real formatter"
            expect(page.get_by_role("button", name="Model routing", exact=True)).to_contain_text("Auto")
            page.wait_for_function("() => {const e=document.querySelector('.message-list'); return e && e.scrollHeight-e.clientHeight-e.scrollTop < 2}")
            transcript = page.locator(".message-list")
            transcript.hover()
            page.mouse.wheel(0, -900)
            latest = page.get_by_role("button", name="Jump to latest messages")
            expect(latest).to_be_visible()
            reading_top = transcript.evaluate("e => e.scrollTop")
            page.locator("textarea").fill("Continue the controlled UI fixture")
            page.get_by_role("button", name="Send message").click()
            page.wait_for_function("() => document.querySelector('.message-list').textContent.includes('Controlled stream 4')")
            expect(page.locator(".chat-sources")).to_have_count(2)
            assert "__SOURCES__" not in page.locator(".message-list").inner_text()
            assert abs(transcript.evaluate("e => e.scrollTop") - reading_top) < 3
            expect(page.locator('.composer')).to_have_attribute('data-state', 'active')
            follow_up = page.get_by_role('textbox', name='Draft a follow-up for Falcon')
            expect(follow_up).to_be_enabled()
            assert follow_up.evaluate('e => e.getBoundingClientRect().height') <= 36
            follow_up.fill('Keep this follow-up draft')
            follow_up.press('Enter')  # Busy guard must preserve the draft, not send it.
            expect(page.get_by_role('button', name='Stop generating')).to_be_visible()
            page.screenshot(path=str(tmp_path / "reading-during-stream.png"))
            latest.click()
            continue_stream.set()
            page.wait_for_function("() => {const e=document.querySelector('.message-list'); return e.scrollHeight-e.clientHeight-e.scrollTop < 2}")
            page.wait_for_function("() => document.querySelector('.message-list').textContent.includes('Controlled stream DONE')")
            page.wait_for_function("() => {const e=document.querySelector('.message-list'); return e.scrollHeight-e.clientHeight-e.scrollTop < 2}")
            expect(latest).not_to_be_visible()
            expect(page.locator('.composer')).to_have_attribute('data-state', 'idle')
            expect(page.locator(".chat-sources")).to_have_count(2)
            expect(page.get_by_role('textbox', name='Message Falcon')).to_have_value('Keep this follow-up draft')
            assert page.locator('textarea').evaluate('e => e.getBoundingClientRect().height') >= 76
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
            page.screenshot(path=str(tmp_path / "latest-after-stream.png"))
            assert unexpected == []
            assert len(stream_requests) == 1  # Enter during execution must not overlap requests.
            with page.expect_response(lambda response: urlparse(response.url).path == '/api/v1/chat-stream'):
                page.get_by_role('button', name='Send message').click()
            expect(page.locator('.composer')).to_have_attribute('data-state', 'active')
            next_draft = page.get_by_role('textbox', name='Draft a follow-up for Falcon')
            next_draft.fill('Retain this draft after stopping')
            page.get_by_role('button', name='Stop generating').click()
            expect(page.locator('.composer')).to_have_attribute('data-state', 'idle')
            expect(page.get_by_role('textbox', name='Message Falcon')).to_have_value('Retain this draft after stopping')
            expect(page.get_by_role('button', name='Stop generating')).not_to_be_visible()
            assert len(stream_requests) == 2
            assert all("provider" not in request and "model" not in request for request in stream_requests)
            assert unexpected == []
            browser.close()
    finally:
        continue_stream.set()
        server.shutdown()
        server.server_close()
        serving.join(timeout=5)


@pytest.mark.parametrize("viewport", VIEWPORTS, ids=["desktop", "laptop", "tablet", "mobile"])
def test_persisted_background_work_refreshes_without_blocking_chat(viewport, chat_build_snapshot):
    """Controlled HTTP observations verify UI continuity, not cloud execution."""
    unexpected = []
    detail_reads = []
    stream_requests = []
    job = {"id": "background-fixture", "title": "Persisted background task", "goal": "UI fixture",
           "status": "running", "worker_active": True}
    responses = {
        "/api/v1/chats": [{"id": 1, "title": "Background fixture", "project_id": None}],
        "/api/v1/projects": [],
        "/api/v1/commercial/subscription": {"plan": "pro", "status": "active"},
        "/api/v1/chat/1": [],
        "/api/v1/chat/1/context": {"finance_symbol": None, "news_story_id": None},
        "/api/v1/chat/1/work": {"jobs": [job], "has_more": False, "next_offset": None},
    }

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/v1/work/jobs/background-fixture":
                detail_reads.append(job["status"])
                payload = job
            elif path in responses:
                payload = responses[path]
            elif path.startswith("/api/"):
                unexpected.append(path)
                self.send_error(404)
                return
            else:
                super().do_GET()
                return
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            path = urlparse(self.path).path
            if path != "/api/v1/chat-stream":
                unexpected.append(path)
                self.send_error(404)
                return
            stream_requests.append(json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)))))
            body = b"Follow-up accepted while Work remains active."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(chat_build_snapshot)))
    serving = Thread(target=server.serve_forever, daemon=True)
    serving.start()
    try:
        with sync_playwright() as runtime:
            if not Path(runtime.chromium.executable_path).is_file():
                pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
            browser = runtime.chromium.launch()
            context = browser.new_context(viewport=viewport)
            payload = base64.urlsafe_b64encode(b'{"sub":"ui-fixture"}').decode().rstrip("=")
            context.add_init_script(f"localStorage.setItem('falcon_token', 'fixture.{payload}.ui-only')")
            context.route("**/*", lambda route: route.continue_()
                          if urlparse(route.request.url).hostname == "127.0.0.1" else route.abort())
            page = context.new_page()
            page.set_default_timeout(15000)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            if page.get_by_role("button", name="Open navigation").is_visible():
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Background fixture", exact=True).click()
            expect(page.locator(".composer")).to_have_attribute("data-state", "active")
            follow_up = page.get_by_role("textbox", name="Draft a follow-up for Falcon")
            expect(follow_up).to_be_enabled()
            follow_up.fill("Ask while background Work runs")
            page.get_by_role("button", name="Send message").click()
            expect(page.get_by_text("Follow-up accepted while Work remains active.", exact=True)).to_be_visible()
            expect(page.locator(".composer")).to_have_attribute("data-state", "active")
            follow_up.fill("Preserve this draft after completion")
            job.update(status="completed", worker_active=False)
            try:
                expect(page.locator(".composer")).to_have_attribute("data-state", "idle", timeout=15000)
            except AssertionError as exc:
                # Keep the original deadline/assertion. Record only fixture
                # observations so a sporadic failure can be diagnosed without
                # publishing conversation text or captured application logs.
                visibility = page.evaluate("({hidden:document.hidden,online:navigator.onLine})")
                raise AssertionError(
                    f"{exc}\nWork fixture polling: statuses={detail_reads}; browser={visibility}; "
                    f"stream_requests={len(stream_requests)}; unexpected_paths={unexpected}"
                ) from exc
            expect(page.get_by_role("textbox", name="Message Falcon")).to_have_value("Preserve this draft after completion")
            page.locator(".conversation-work-history summary").click()
            expect(page.locator(".conversation-work-row")).to_contain_text("completed")
            assert len(detail_reads) >= 1
            assert len(stream_requests) == 1
            assert unexpected == []
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        serving.join(timeout=5)
