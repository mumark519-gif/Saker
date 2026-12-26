"""Saker's browser inside embedded frames (iframes), against a real Chromium: booking widgets, embedded forms, payment
boxes and cookie notices from another site are read and used like the rest of the page, adverts are left out, and a
click by position on a button inside a frame still waits for the person's OK."""
from __future__ import annotations

import http.server
import re
import threading
from types import SimpleNamespace

import pytest
from auth_support import _auth

from app.services import agent_browser

pytest.importorskip("playwright.sync_api")


def _chromium_ready() -> bool:
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(not _chromium_ready(), reason="BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")

WIDGET = b"""<html><body style="margin:0"><h2>Tables for tonight</h2>
<form onsubmit="event.preventDefault();document.getElementById('done').textContent='Booked for '+document.getElementById('who').value+' at '+document.getElementById('time').value">
<input id=who aria-label="Your name" style="position:absolute;left:10px;top:60px;width:200px">
<select id=time aria-label="Time" style="position:absolute;left:10px;top:110px"><option>7pm</option><option>8pm</option></select>
<button type=submit style="position:absolute;left:10px;top:200px;width:200px;height:40px">Confirm booking</button></form>
<p id=done style="position:absolute;left:300px;top:60px"></p></body></html>"""

CARD = b"""<html><body style="margin:0"><input name=cardnumber autocomplete=cc-number aria-label="Card number">
<button onclick="document.getElementById('paid').textContent='Paid with card ending '+document.querySelector('input').value.slice(-4)">Pay PKR 2,000</button>
<p id=paid></p></body></html>"""

CONSENT = b"""<html><body><p>We use cookies to improve your visit.</p><button onclick="parent.postMessage('consent','*')">Accept all</button>
<button onclick="parent.postMessage('consent','*')">Reject all</button></body></html>"""

AD = b"""<html><body><a href="#">Buy now cheap watches</a></body></html>"""


def _page(embed: str) -> dict[str, bytes]:
    return {
        "/booking": f"""<html><title>Cafe Lahore</title><body style="margin:0"><h1 style="height:100px;margin:0">Book a table</h1>
<iframe src="{embed}/widget" title="Booking" width=600 height=300 style="position:absolute;left:0;top:100px;border:0"></iframe>
<iframe src="{embed}/doubleclick.net/ad" width=300 height=250 style="position:absolute;left:620px;top:100px;border:0"></iframe>
<p style="margin-top:320px">Open daily from noon.</p></body></html>""".encode(),
        "/checkout": f"""<html><title>Checkout</title><body><h1>Pay for your order</h1>
<iframe src="{embed}/card" width=500 height=200 style="border:0"></iframe></body></html>""".encode(),
        "/news": f"""<html><title>Daily News</title><body><h1>Headlines</h1><a href="/story">Top story</a>
<iframe id="sp_message_iframe_1" src="{embed}/consent" style="position:fixed;bottom:0;left:0;width:100%;height:200px;border:0"></iframe>
<script>addEventListener('message', () => document.getElementById('sp_message_iframe_1').remove())</script></body></html>""".encode(),
    }


def _serve(pages: dict[str, bytes]) -> http.server.ThreadingHTTPServer:
    class Site(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = pages.get(self.path.split("?")[0], b"<html><body>Not here</body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture()
def sites(monkeypatch):
    # The embedded parts come from another site (localhost vs 127.0.0.1), like a real booking or payment widget.
    embed_server = _serve({"/widget": WIDGET, "/card": CARD, "/consent": CONSENT, "/doubleclick.net/ad": AD})
    embed = f"http://localhost:{embed_server.server_address[1]}"
    main_server = _serve(_page(embed))
    main = f"http://127.0.0.1:{main_server.server_address[1]}"
    monkeypatch.setattr(agent_browser, "safe_url", lambda url: url if url.startswith((main, embed, "about:")) else (_ for _ in ()).throw(agent_browser.BrowserError("Private address blocked")))
    yield main
    main_server.shutdown()
    embed_server.shutdown()


def _ref(text: str, label: str) -> str:
    return re.search(r"\[((?:f\d+)?e\d+)\][^\n]*\"" + re.escape(label), text).group(1)


def _job(client, name: str):
    from app.database import SessionLocal
    from app.models import Project

    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": name, "description": ""}).json()
    with SessionLocal() as db:
        return SimpleNamespace(id=f"t-{name}", username=db.get(Project, project["id"]).username, project_id=project["id"])


def test_a_booking_widget_from_another_site_is_read_and_used(client, sites):
    from app.database import SessionLocal

    job = _job(client, "frames-booking")
    with SessionLocal() as db:
        try:
            text, _ = agent_browser.act(db, job, {"action": "open", "url": f"{sites}/booking"})
            # The widget's things and text are on the page Saker reads, marked as embedded; the advert is not.
            name = _ref(text, "Your name")
            assert name.startswith("f1e") and "(inside embedded localhost)" in text
            assert "Inside the embedded part from localhost" in text and "Tables for tonight" in text
            assert "Buy now cheap" not in text and "Open daily from noon" in text

            text, _ = agent_browser.act(db, job, {"action": "batch", "steps": [
                {"action": "type", "ref": name, "text": "Umar"},
                {"action": "select", "ref": _ref(text, "Time"), "value": "8pm"}]})
            assert "1. type: done" in text and "2. select: done" in text and '= "Umar"' in text and '= "8pm"' in text

            # Confirming inside the frame waits for the person's OK, by ref and by a click on the same spot.
            confirm = _ref(text, "Confirm booking")
            assert agent_browser.needs_ok(db, job, {"action": "click", "ref": confirm}).startswith('Click "Confirm booking"')
            assert agent_browser.needs_ok(db, job, {"action": "click", "x": 50, "y": 320}).startswith('Click "Confirm booking"')
            assert agent_browser.needs_ok(db, job, {"action": "click", "x": 50, "y": 170}) is None  # the name box: nothing to approve
            batch, _ = agent_browser.act(db, job, {"action": "batch", "steps": [{"action": "click", "x": 50, "y": 320}]})
            assert "needs the person's OK" in batch and "Booked for" not in batch

            target = agent_browser.identity(agent_browser.element(db, job, confirm))
            text, _ = agent_browser.act(db, job, {"action": "click", "ref": confirm}, approved_target=target)
            assert "Booked for Umar at 8pm" in text

            found, _ = agent_browser.act(db, job, {"action": "find", "query": "tables tonight"})
            assert "Tables for tonight" in found
            readable, _ = agent_browser.act(db, job, {"action": "page_text"})
            assert "[Embedded part from localhost]" in readable and "Booked for Umar" in readable
        finally:
            agent_browser.close(job.id)


def test_card_boxes_in_a_payment_frame_are_typed_by_the_person(client, sites):
    from app.database import SessionLocal

    job = _job(client, "frames-card")
    with SessionLocal() as db:
        try:
            text, _ = agent_browser.act(db, job, {"action": "open", "url": f"{sites}/checkout"})
            card = _ref(text, "Card number")
            assert "(sensitive: ask the person)" in text.split(f"[{card}]")[1].splitlines()[0]
            with pytest.raises(agent_browser.BrowserError, match="ask_person_to_type"):
                agent_browser.act(db, job, {"action": "type", "ref": card, "text": "4242424242424242"})

            fields = agent_browser.sign_in_fields(db, job, [{"ref": card}])
            assert fields[0]["secret"] is True
            text, _ = agent_browser.fill_by_person(db, job, fields, {card: "4242424242424242"}, _ref(text, "Pay PKR 2,000"))
            assert "Paid with card ending 4242" in text and "4242424242424242" not in text
        finally:
            agent_browser.close(job.id)


def test_a_cookie_notice_in_a_frame_is_pointed_out_and_closes(client, sites):
    from app.database import SessionLocal

    job = _job(client, "frames-consent")
    with SessionLocal() as db:
        try:
            text, _ = agent_browser.act(db, job, {"action": "open", "url": f"{sites}/news"})
            popup = text.split("A pop-up is open")[1].split("Things you can use")[0]
            assert '"Reject all"' in popup
            text, _ = agent_browser.act(db, job, {"action": "click", "ref": _ref(popup, "Reject all")})
            assert "A pop-up is open" not in text and "We use cookies" not in text and '"Top story"' in text

            # A ref from a frame that has gone says so plainly.
            with pytest.raises(agent_browser.BrowserError, match="Read the page again"):
                agent_browser.act(db, job, {"action": "click", "ref": "f1e1"})
        finally:
            agent_browser.close(job.id)
