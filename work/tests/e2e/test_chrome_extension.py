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


# A shop page with parts from another website: a booking form, a cookie notice and an advert.
BOOK = b"""<!doctype html><html><head><title>Cafe</title></head><body><h1>Our cafe</h1><button>Menu</button>
<iframe src="OTHER/book" width="500" height="260"></iframe><iframe src="OTHER/consent" width="500" height="120"></iframe>
<iframe src="OTHER/doubleclick.net/ad" width="300" height="200"></iframe><iframe src="OTHER/book" width="1" height="1"></iframe></body></html>"""
PARTS = {
    "/book": b"""<h2>Tables tonight</h2><form onsubmit="event.preventDefault(); document.querySelector('#ok').textContent =
 'Booked for ' + who.value + ' at ' + time.value"><input id="who" aria-label="Your name"><select id="time" aria-label="Time">
 <option>7pm</option><option>8pm</option></select><button>Confirm booking</button></form><p id="ok"></p>""",
    "/consent": b"""<p>We use cookies on this site.</p><button onclick="document.body.innerHTML='<p>Your choice is saved, thank you.</p>'">Accept all</button>""",
    "/doubleclick.net/ad": b"""<a href="#">Buy now cheap watches</a>""",
}


class _Shop(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        other = f"http://localhost:{self.server.server_address[1]}".encode()  # another website than 127.0.0.1
        self.wfile.write(BOOK.replace(b"OTHER", other) if self.path == "/cafe" else PARTS.get(self.path, SHOP))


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

            # Parts of a page from another website are read and used too, with the same approval; adverts are left out.
            cafe = chrome_link.run(db, username, {"action": "navigate", "tab": tab, "url": f"{shop_url}cafe"}, wait=30)["text"]
            assert "from localhost" in cafe and "Tables tonight" in cafe and "cheap watches" not in cafe

            def ref_of(text, what):
                return int(next(ln for ln in text.splitlines() if ln.startswith("[") and what in ln).split("]")[0][1:])

            who, time_, confirm = (ref_of(cafe, what) for what in ("Your name", "Time", "Confirm booking"))
            assert who > 1000 and ref_of(cafe, "Menu") < 1000
            assert chrome_link.needs_ok(db, username, {"action": "click", "tab": tab, "ref": ref_of(cafe, "Accept all")}) is None
            step = {"action": "click", "tab": tab, "ref": confirm}
            label = chrome_link.needs_ok(db, username, step)
            assert label == 'Click "Confirm booking" on 127.0.0.1 (inside localhost)'
            filled = chrome_link.run(db, username, {"action": "batch", "steps": [
                {"action": "type", "tab": tab, "ref": who, "text": "Umar"},
                {"action": "select", "tab": tab, "ref": time_, "option": "8pm"}, step]}, wait=60)
            assert [x["ok"] for x in filled["steps"]] == [True, True, False] and "Booked for" not in filled["text"]
            assert "needs the person's OK" in filled["steps"][2]["note"] and '= "Umar"' in filled["text"]
            found = chrome_link.run(db, username, {"action": "find", "tab": tab, "query": "confirm booking"}, wait=30)["text"]
            assert "(inside localhost)" in found
            done = chrome_link.run(db, username, {**step, "ref": ref_of(found, "Confirm booking")}, wait=30, approved=label)
            assert "Booked for Umar at 8pm" in done["text"]
            # Enter without a ref goes where Saker last was: the booking form, so it asks as well.
            chrome_link.run(db, username, {"action": "type", "tab": tab, "ref": who, "text": "Sara"}, wait=30)
            enter = {"action": "key", "tab": tab, "keys": "Enter"}
            label = chrome_link.needs_ok(db, username, enter)
            assert label == "Submit what's typed on 127.0.0.1 (inside localhost)"
            assert "Booked for Sara" in chrome_link.run(db, username, enter, wait=30, approved=label)["text"]
            assert "Tables tonight" in chrome_link.run(db, username, {"action": "page_text", "tab": tab}, wait=30)["text"]
            with pytest.raises(chrome_link.ChromeError, match="from another website"):
                chrome_link.run(db, username, {"action": "click", "tab": tab, "x": 250, "y": 200}, wait=30)
            chrome_link.run(db, username, {"action": "navigate", "tab": tab, "url": shop_url}, wait=30)
            with pytest.raises(chrome_link.ChromeError, match="Read the page again"):
                chrome_link.run(db, username, {"action": "hover", "tab": tab, "ref": who}, wait=30)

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
