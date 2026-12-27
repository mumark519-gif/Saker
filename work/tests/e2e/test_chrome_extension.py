"""The real Saker for Chrome extension, loaded into Chromium: link it with a code, then Saker opens a page, reads it,
types into a field (never a password), clicks, and gets the results back over the long-poll."""
from __future__ import annotations

import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_work_journey import stack  # noqa: F401 - fixture

from app.database import SessionLocal
from app.services import chrome_link

EXTENSION = Path(__file__).resolve().parents[2] / "chrome-extension"
SHOP = b"""<!doctype html><html><head><title>Shop admin</title></head><body>
<h1>Orders</h1><p>3 orders waiting.</p>
<form onsubmit="event.preventDefault(); document.querySelector('#out').textContent = 'Searched: ' + this.q.value;">
  <input name="q" aria-label="Search orders"><input type="password" name="pw" aria-label="Password">
</form>
<p id="out"></p><button onclick="this.textContent='Shipped!'">Mark shipped</button>
<form onsubmit="event.preventDefault(); document.querySelector('#sent').textContent = 'Reply is out';">
  <textarea aria-label="Reply"></textarea><button>Senden</button></form><p id="sent"></p></body></html>"""


class _Shop(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(SHOP)


def test_the_extension_links_and_runs_steps_in_chrome(stack, tmp_path, monkeypatch):  # noqa: F811
    if not os.path.exists(EXTENSION / "manifest.json"):
        pytest.skip("no extension")
    shop = ThreadingHTTPServer(("127.0.0.1", 0), _Shop)
    threading.Thread(target=shop.serve_forever, daemon=True).start()
    shop_url = f"http://127.0.0.1:{shop.server_address[1]}/"
    api = stack["url"]  # the web server proxies /api to the API
    import httpx

    code = httpx.post(f"{api}/api/v1/chrome/code", headers={"Authorization": f"Bearer {stack['token']}"}).json()["code"]
    with sync_playwright() as runtime:
        if not Path(runtime.chromium.executable_path).is_file():
            pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
        context = runtime.chromium.launch_persistent_context(
            str(tmp_path / "profile"), headless=True, channel="chromium",
            args=[f"--disable-extensions-except={EXTENSION}", f"--load-extension={EXTENSION}", "--no-sandbox"])
        worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=15000)
        # What the popup does after you type the code: pair, keep the token, and the worker starts polling.
        reply = worker.evaluate("""async ([server, code]) => {
            const r = await fetch(server + '/api/v1/chrome/pair', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                  body: JSON.stringify({code, name: 'Test Chrome'})});
            const d = await r.json();
            await chrome.storage.local.set({server, token: d.token, paused: false});
            return d;
        }""", [api, code])
        assert reply and reply.get("token")
        with SessionLocal() as db:
            username = db.query(chrome_link.ChromeDevice).filter(chrome_link.ChromeDevice.name == "Test Chrome").one().username
            for _ in range(60):  # wait until the extension has polled once
                if chrome_link.devices(db, username)[0]["online"]:
                    break
                threading.Event().wait(0.25)
                db.commit()

            opened = chrome_link.run(db, username, {"action": "open", "url": shop_url}, wait=30)
            assert opened["title"] == "Shop admin" and "3 orders waiting." in opened["text"]
            refs = {line.split("]")[0][1:]: line for line in opened["text"].splitlines() if line.startswith("[")}
            search = next(r for r, line in refs.items() if "Search orders" in line)
            password = next(r for r, line in refs.items() if "Password" in line)
            button = next(r for r, line in refs.items() if "Mark shipped" in line)

            typed = chrome_link.run(db, username, {"action": "type", "tab": opened["tab"], "ref": int(search), "text": "late", "submit": True}, wait=30)
            assert "Searched: late" in typed["text"]
            with pytest.raises(chrome_link.ChromeError, match="never types passwords"):
                chrome_link.run(db, username, {"action": "type", "tab": opened["tab"], "ref": int(password), "text": "hunter2"}, wait=30)
            clicked = chrome_link.run(db, username, {"action": "click", "tab": opened["tab"], "ref": int(button)}, wait=30)
            assert "Shipped!" in clicked["text"]

            # Submitting a form (whatever its language) needs the person's OK, also inside a batch; the extension
            # refuses it without one, and refuses if the button isn't the one they approved.
            tab = opened["tab"]
            read = chrome_link.run(db, username, {"action": "read", "tab": tab}, wait=30)["text"]
            reply_box, send = (int(next(ln for ln in read.splitlines() if ln.startswith("[") and what in ln).split("]")[0][1:])
                               for what in ("Reply", "Senden"))
            step = {"action": "click", "tab": tab, "ref": send}
            label = chrome_link.needs_ok(db, username, step)
            assert label == 'Click "Senden" on 127.0.0.1'
            assert chrome_link.needs_ok(db, username, {"action": "click", "tab": tab, "ref": int(button)}) is None
            with pytest.raises(chrome_link.ChromeError, match="needs the person's OK"):
                chrome_link.run(db, username, step, wait=30)
            batch = chrome_link.run(db, username, {"action": "batch", "steps": [
                {"action": "type", "tab": tab, "ref": reply_box, "text": "On its way"}, step]}, wait=60)
            assert [s["ok"] for s in batch["steps"]] == [True, False] and "Reply is out" not in batch["text"]
            with pytest.raises(chrome_link.ChromeError, match="page changed"):
                chrome_link.run(db, username, step, wait=30, approved='Click "Cancel" on 127.0.0.1')
            sent = chrome_link.run(db, username, step, wait=30, approved=label)
            assert "Reply is out" in sent["text"]

            tabs = chrome_link.run(db, username, {"action": "tabs"}, wait=30)
            assert [t["id"] for t in tabs["tabs"]] == [opened["tab"]]
            with pytest.raises(chrome_link.ChromeError, match="isn't one of Saker's tabs"):
                chrome_link.run(db, username, {"action": "read", "tab": 999999}, wait=30)

        # The side panel itself: choices are remembered, a chat can be started, and signing out asks first.
        panel = context.new_page()
        problems = []
        panel.on("pageerror", lambda e: problems.append(str(e)))
        panel.set_viewport_size({"width": 360, "height": 640})
        panel.goto(f"chrome-extension://{worker.url.split('/')[2]}/panel.html")
        panel.locator("#modeBtn").click()
        panel.get_by_role("menuitemradio", name="Plan first").click()
        panel.reload()
        expect(panel.locator("#modeBtn")).to_have_text("Plan first")
        panel.locator("#scopeBtn").click()
        panel.get_by_role("menuitemradio", name="No tab").click()
        panel.get_by_role("textbox", name="Message Saker").fill("Say hello")
        panel.keyboard.press("Enter")
        expect(panel.locator(".bubble")).to_have_text("Say hello", timeout=20000)
        panel.locator("#menuBtn").click()
        panel.get_by_role("menuitem", name="Sign out").click()
        panel.locator("#outDialog").get_by_role("button", name="Sign out").click()
        expect(panel.get_by_role("button", name="Sign in to Saker")).to_be_visible()
        with SessionLocal() as db:
            assert chrome_link.devices(db, username) == []  # its key is off at Saker too
        assert panel.evaluate("document.documentElement.scrollWidth") <= 360
        assert problems == []
        context.close()
    shop.shutdown()
