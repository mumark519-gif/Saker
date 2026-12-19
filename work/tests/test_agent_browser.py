"""Saker's browser in tasks, against a real Chromium and a small local site:
sign in (the person types the password, the model never sees it), write a post, and publish only after approval."""
from __future__ import annotations

import http.server
import json
import re
import threading

import pytest
from auth_support import _auth
from test_media_editing import FakeModel, _tool

from app.services import agent_browser, agent_loop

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

PUBLISHED: list[str] = []
SIGN_INS: list[str] = []

LOGIN = b"""<html><title>Sign in - Bakery Admin</title><body><h1>Sign in</h1>
<form method=post action=/login><label for=em>Email</label><input id=em name=email type=email>
<label for=pw>Password</label><input id=pw name=password type=password><button type=submit>Sign in</button></form></body></html>"""
ADMIN = b"""<html><title>Dashboard - Bakery Admin</title><body><h1>Welcome back</h1>
<form method=post action=/publish><textarea name=body aria-label="New post"></textarea>
<button type=submit>Publish post</button></form><a href=/stats>Stats</a></body></html>"""


COVERED = b"""<html><title>News</title><body><a href="/story" style="display:block;margin:200px">Top story</a>
<div id="cookie-banner" role="dialog" aria-label="Cookies" style="position:fixed;inset:0;background:rgba(0,0,0,.5)">
<button onclick="document.getElementById('cookie-banner').remove()">Reject all</button></div></body></html>"""


TOOLS = b"""<html><title>Shop</title><body><main><h1>Wireless earbuds</h1><h2>Filters</h2>
<label>Sort <select id=sort><option value=pop>Popular</option><option value=low>Price: low to high</option></select></label>
<label><input type=checkbox id=stock> In stock only</label>
<button id=more onmouseenter="document.getElementById('menu').hidden=false">More</button>
<div id=menu hidden><a href="#help">Help centre</a></div>
<my-card></my-card>
<canvas id=map width=200 height=100 style="display:block" onclick="document.title='clicked map'"></canvas>
<form onsubmit="event.preventDefault();document.getElementById('out').textContent='sent'"><input aria-label="Your name" id=name>
<button type=submit>Send message</button></form><p id=out></p>
<p>AirBeat Pro ANC costs PKR 4,799 and has 30 hours of battery.</p>
<script>customElements.define('my-card', class extends HTMLElement { constructor() { super();
  this.attachShadow({mode: 'open'}).innerHTML = '<button onclick="this.textContent=\\'Added\\'">Add to cart</button>'; } });
console.error('price widget failed'); fetch('/nope').catch(() => {});</script></main></body></html>"""


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body: bytes, status=200, headers=None):
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        signed = "session=ok" in (self.headers.get("Cookie") or "")
        if self.path.startswith("/covered"):
            return self._send(COVERED)
        if self.path.startswith("/tools"):
            return self._send(TOOLS)
        if self.path.startswith("/nope"):
            return self._send(b"gone", 404)
        if self.path.startswith("/admin"):
            return self._send(ADMIN) if signed else self._send(b"", 302, {"Location": "/login"})
        self._send(LOGIN)

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        fields = dict(p.split("=", 1) for p in data.split("&") if "=" in p)
        if self.path == "/login":
            SIGN_INS.append(fields.get("password", ""))
            if fields.get("password") == "hunter2%21":
                return self._send(b"", 302, {"Location": "/admin", "Set-Cookie": "session=ok; Path=/"})
            return self._send(LOGIN)
        if self.path == "/publish":
            PUBLISHED.append(fields.get("body", ""))
            return self._send(b"<html><title>Published</title><body>Your post is live.</body></html>")


@pytest.fixture()
def site(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(agent_browser, "safe_url", lambda url: url if url.startswith(base) or url.startswith("about:") else (_ for _ in ()).throw(agent_browser.BrowserError("Private address blocked")))
    PUBLISHED.clear()
    SIGN_INS.clear()
    yield base
    server.shutdown()


def _ref(results, label):
    texts = []
    for result in results if isinstance(results, list) else []:
        content = result.get("content")
        texts += [b["text"] for b in content if b.get("type") == "text"] if isinstance(content, list) else [str(content)]
    for line in "\n".join(texts).splitlines():
        if f'"{label}' in line and line.startswith("[e"):
            return line[1:line.index("]")]
    raise AssertionError(f"{label} not on the page: {texts}")


def test_sign_in_write_and_publish_with_approval(client, monkeypatch, site):
    from billing_support import grant_paid_code

    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "Bakery", "description": ""}).json()

    class Driver(FakeModel):
        """Plays the model: reads the refs from the real page it was shown."""

        def __init__(self):
            super().__init__([])
            self.step = 0

        def __call__(self, *, system, messages, tools, model, max_tokens, on_text, tool_choice=None):
            import copy
            self.calls.append({"system": system, "messages": copy.deepcopy(messages), "tools": [t["name"] for t in tools]})
            self.step += 1
            last = messages[-1]["content"] if messages else ""
            plan = {
                1: lambda: _tool("browser", {"action": "open", "url": f"{site}/admin"}, "s1"),
                2: lambda: _tool("browser", {"action": "type", "ref": _ref(last, 'Email'), "text": "owner@bakery.test"}, "s2"),
                3: lambda: _tool("ask_person_to_type", {"reason": "Sign in to your bakery admin", "submit_ref": _ref(last, 'Sign in'),
                                                        "fields": [{"ref": _ref(last, 'Password')}]}, "s3"),
                4: lambda: _tool("browser", {"action": "type", "ref": _ref(last, 'New post'), "text": "Fresh croissants at 7am!"}, "s4"),
                5: lambda: _tool("browser", {"action": "click", "ref": _ref(last, 'Publish post')}, "s5"),
                6: lambda: {"type": "text", "text": "Your post is live."},
            }
            block = plan[self.step]()
            if block["type"] == "text":
                on_text(block["text"])
            return {"content": [block], "stop_reason": "tool_use" if block["type"] == "tool_use" else "end_turn",
                    "input_tokens": 10, "output_tokens": 10, "cost_usd": 0.0}

    model = Driver()
    monkeypatch.setattr(agent_loop, "call_model", model)
    created = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Post about croissants", "engine": "agent"}).json()
    job = client.post(f"/work/jobs/{created['id']}/run", headers=headers).json()

    # Saker had the browser, saw the real sign-in page (with a screenshot), and handed the password to the person.
    assert "browser" in model.calls[0]["tools"] and "ask_person_to_type" in model.calls[0]["tools"]
    first_page = model.calls[1]["messages"][-1]["content"][0]["content"]
    assert "Sign in - Bakery Admin" in first_page[0]["text"] and first_page[1]["type"] == "image"
    assert "(sensitive: ask the person)" in first_page[0]["text"]
    assert job["status"] == "waiting_input"
    card = next(e for e in job["agent"]["transcript"] if e["type"] == "secure_input")
    assert card["fields"][0]["secret"] is True and card["site"] == "127.0.0.1"
    shot = client.get(f"/work/jobs/{job['id']}/agent/browser.jpg", headers=headers)
    assert shot.status_code == 200 and shot.content[:2] == b"\xff\xd8"

    # The person types it; it reaches the site and nothing stores it.
    pw_ref = card["fields"][0]["ref"]
    job = client.post(f"/work/jobs/{job['id']}/agent/secure-input", headers=headers, json={"values": {pw_ref: "hunter2!"}}).json()
    assert SIGN_INS == ["hunter2%21"]
    everything = json.dumps(job) + json.dumps(model.calls)
    assert "hunter2" not in everything
    from app.database import SessionLocal
    from app.models import WorkJob, WorkSession
    with SessionLocal() as db:
        row = db.query(WorkSession).filter(WorkSession.project_id == project["id"]).one()
        assert "hunter2" not in json.dumps(db.get(WorkJob, job["id"]).plan_json) and "session" not in (row.browser_state_encrypted or "")

    # Publishing waits for approval, then goes through.
    assert job["status"] == "waiting_approval" and PUBLISHED == []
    approval = next(e for e in job["agent"]["transcript"] if e["type"] == "approval")
    assert approval["label"] == 'Click "Publish post" on 127.0.0.1'
    job = client.post(f"/work/jobs/{job['id']}/agent/decision", headers=headers, json={"approve": True}).json()
    assert job["status"] == "completed", job.get("error")
    assert PUBLISHED == ["Fresh+croissants+at+7am%21"]

    # Signed in for later tasks in this project; the person can sign Saker out.
    assert client.get(f"/work/care/projects/{project['id']}/sign-ins", headers=headers).json()["sites"] == ["127.0.0.1"]
    assert client.delete(f"/work/care/projects/{project['id']}/sign-ins", headers=headers).json()["sites"] == []


def test_typing_a_password_is_refused_and_private_addresses_are_blocked(client, site):
    from types import SimpleNamespace

    from app.database import SessionLocal
    from app.models import Project

    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "x", "description": ""}).json()
    with SessionLocal() as db:
        owner = db.get(Project, project["id"]).username
        job = SimpleNamespace(id="t-refuse", username=owner, project_id=project["id"])
        try:
            text, _ = agent_browser.act(db, job, {"action": "open", "url": f"{site}/login"})
            pw = re.search(r"\[(e\d+)\] input\[password\]", text).group(1)
            with pytest.raises(agent_browser.BrowserError, match="ask_person_to_type"):
                agent_browser.act(db, job, {"action": "type", "ref": pw, "text": "guess"})
            with pytest.raises(agent_browser.BrowserError, match="Private"):
                agent_browser.act(db, job, {"action": "open", "url": "http://169.254.169.254/latest"})
            assert agent_browser.needs_ok(db, job, {"action": "click", "ref": re.search(r"\[(e\d+)\][^\n]*Sign in", text).group(1)})
        finally:
            agent_browser.close(job.id)


def test_pop_ups_are_pointed_out_and_covered_clicks_say_why(client, site):
    from types import SimpleNamespace

    from app.database import SessionLocal
    from app.models import Project

    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "news", "description": ""}).json()
    with SessionLocal() as db:
        job = SimpleNamespace(id="t-popup", username=db.get(Project, project["id"]).username, project_id=project["id"])
        try:
            text, _ = agent_browser.act(db, job, {"action": "open", "url": f"{site}/covered"})
            assert "A pop-up is open" in text and '"Reject all"' in text.split("Things you can use")[0]
            story = re.search(r"\[(e\d+)\] a \"Top story\"", text).group(1)
            with pytest.raises(agent_browser.BrowserError, match="covering that"):
                agent_browser.act(db, job, {"action": "click", "ref": story})
            reject = re.search(r"\[(e\d+)\] button \"Reject all\"", text).group(1)
            text, _ = agent_browser.act(db, job, {"action": "click", "ref": reject})
            assert "A pop-up is open" not in text
        finally:
            agent_browser.close(job.id)


def test_browser_errors_are_plain():
    assert "didn't respond in time" in agent_browser.plain_error("click", Exception("Locator.click: Timeout 10000ms exceeded."))
    assert "doesn't exist" in agent_browser.plain_error("open", Exception("Page.goto: net::ERR_NAME_NOT_RESOLVED at https://x"))
    assert "Locator" not in agent_browser.plain_error("click", Exception("Locator.click: Element is detached"))


def test_the_person_drives_the_same_tab_saker_uses(client, site, monkeypatch):
    """Saker's worker reaches the browser through the web server; the person drives that same tab and signs in themselves."""
    import dataclasses
    import socket
    import time as _time

    import uvicorn

    from app.core import settings as settings_module
    from app.core.settings import settings
    from app.database import SessionLocal
    from app.main import app
    monkeypatch.setattr(settings_module, "settings", dataclasses.replace(settings, saker_internal_token="test-internal-token"))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        _time.sleep(0.05)
    monkeypatch.setenv("SAKER_BROWSER_URL", f"http://127.0.0.1:{port}")
    try:
        assert agent_browser.connect_remote()
        from billing_support import grant_paid_code
        _, headers = _auth(client)
        grant_paid_code(client, headers)
        project = client.post("/projects", headers=headers, json={"name": "Shop", "description": ""}).json()
        created = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Look at the admin", "engine": "agent"}).json()
        from app.models import WorkJob
        with SessionLocal() as db:
            job = db.get(WorkJob, created["id"])
            # Saker (through the server) opens the admin and lands on the sign-in page.
            text, shown = agent_browser.act(db, job, {"action": "open", "url": f"{site}/admin"})
            assert "Sign in - Bakery Admin" in text and shown["image"]["data"]
            assert agent_browser.tab_url(job.id).endswith("/login")
        # The person drives that same tab: clicks the password box, types, presses Enter.
        drive = lambda body: client.post(f"/work/jobs/{created['id']}/browser/drive", headers=headers, json=body)  # noqa: E731
        view = drive({"kind": "view"}).json()
        assert view["url"].endswith("/login") and view["image"]
        with SessionLocal() as db:
            box = agent_browser._tabs[created["id"]].run(
                lambda t: t.page.locator("#pw").bounding_box())
        drive({"kind": "click", "x": box["x"] + 5, "y": box["y"] + 5})
        drive({"kind": "type", "text": "hunter2!"})
        after = drive({"kind": "key", "key": "Enter"}).json()
        assert after["url"].endswith("/admin") and SIGN_INS[-1] == "hunter2%21"
        # Saker continues, signed in, in the same tab.
        with SessionLocal() as db:
            text, _ = agent_browser.act(db, db.get(WorkJob, created["id"]), {"action": "read"})
            assert "Dashboard - Bakery Admin" in text and "hunter2" not in text
        # Typing words in the address bar searches; the project browser keeps the project's sign-ins.
        assert agent_browser.to_url("best croissant lahore").startswith(agent_browser.SEARCH_URL)
        assert agent_browser.to_url("nbcnews.com") == "https://nbcnews.com"
        p = client.post(f"/work/projects/{project['id']}/browser/drive", headers=headers, json={"kind": "goto", "text": f"{site}/admin"}).json()
        assert p["url"].endswith("/admin")  # signed in already
        assert client.post(f"/work/projects/{project['id']}/browser/drive", headers=headers, json={"kind": "goto", "text": "http://169.254.169.254/"}).status_code == 422
        # Others can't drive it, and the internal door needs the token.
        _, stranger = _auth(client)
        assert client.post(f"/work/jobs/{created['id']}/browser/drive", headers=stranger, json={"kind": "view"}).status_code == 404
        assert client.post("/v1/internal/browser/act", json={"job_id": created["id"]}).status_code == 403
    finally:
        agent_browser._remote = None
        for key in list(agent_browser._tabs):
            agent_browser._close_here(key)
        server.should_exit = True


def test_tabs_open_switch_and_close_for_saker_and_the_person(client, site):
    from types import SimpleNamespace

    from app.database import SessionLocal
    from app.models import Project

    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "tabs", "description": ""}).json()
    with SessionLocal() as db:
        job = SimpleNamespace(id="t-tabs", username=db.get(Project, project["id"]).username, project_id=project["id"])
        try:
            agent_browser.act(db, job, {"action": "open", "url": f"{site}/covered"})
            text, _ = agent_browser.act(db, job, {"action": "new_tab", "url": f"{site}/admin"})
            assert "Open tabs:" in text and "(this one) Sign in - Bakery Admin" in text
            first = re.search(r"\[(t\d+)\] ", text.split("Open tabs:")[1]).group(1)
            text, _ = agent_browser.act(db, job, {"action": "switch_tab", "tab": first})
            assert agent_browser.tab_url(job.id).endswith("/covered")
            # The person uses the same tabs through the live view.
            tab = agent_browser._tabs[job.id]
            state = agent_browser.live_input(tab, {"kind": "state"})
            assert len(state["tabs"]) == 2 and [t["active"] for t in state["tabs"]] == [True, False]
            second = state["tabs"][1]["id"]
            state = agent_browser.live_input(tab, {"kind": "tab_switch", "tab": second})
            assert state["url"].endswith("/login")
            state = agent_browser.live_input(tab, {"kind": "tab_close", "tab": second})
            assert len(state["tabs"]) == 1 and state["url"].endswith("/covered")
            state = agent_browser.live_input(tab, {"kind": "tab_new"})
            assert len(state["tabs"]) == 2 and state["tabs"][1]["active"] and state["url"] == ""
            with pytest.raises(agent_browser.BrowserError, match="isn't open"):
                agent_browser.live_input(tab, {"kind": "tab_switch", "tab": "t999"})
        finally:
            agent_browser.close(job.id)


def test_claude_level_steps_find_hover_select_keys_points_batches_and_logs(client, site):
    from types import SimpleNamespace

    from app.database import SessionLocal
    from app.models import Project

    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "shop", "description": ""}).json()

    def ref(text, label):
        return re.search(r"\[(e\d+)\][^\n]*\"" + re.escape(label), text).group(1)

    with SessionLocal() as db:
        job = SimpleNamespace(id="t-tools", username=db.get(Project, project["id"]).username, project_id=project["id"])
        try:
            text, _ = agent_browser.act(db, job, {"action": "open", "url": f"{site}/tools"})
            assert "Outline: Wireless earbuds" in text and "Filters" in text
            assert '"Add to cart"' in text  # inside a web component's shadow root
            assert 'options: Popular | Price: low to high' in text and "(not checked)" in text

            found, _ = agent_browser.act(db, job, {"action": "find", "query": "battery price"})
            assert "PKR 4,799" in found and "Things you can use" not in found

            readable, _ = agent_browser.act(db, job, {"action": "page_text"})
            assert "30 hours of battery" in readable

            text, _ = agent_browser.act(db, job, {"action": "select", "ref": ref(text, "Sort"), "value": "price: low"})
            assert '= "Price: low to high"' in text
            text, _ = agent_browser.act(db, job, {"action": "select", "ref": ref(text, "In stock only"), "value": "on"})
            assert re.search(r'"In stock only" \(checked', text)
            text, _ = agent_browser.act(db, job, {"action": "hover", "ref": ref(text, "More")})
            assert '"Help centre"' in text
            text, _ = agent_browser.act(db, job, {"action": "click", "ref": ref(text, "Add to cart")})
            assert '"Added"' in text
            text, _ = agent_browser.act(db, job, {"action": "click", "x": 5, "y": 5})  # by position: nothing to approve here
            assert "Page:" in text

            # A batch fills the form but stops before the step that sends something: that one needs the person's OK.
            name = ref(text, "Your name")
            send = ref(text, "Send message")
            text, _ = agent_browser.act(db, job, {"action": "batch", "steps": [
                {"action": "type", "ref": name, "text": "Umar"}, {"action": "press", "key": "Control+a", "ref": name},
                {"action": "click", "ref": send}]})
            assert "1. type: done" in text and "2. press: done" in text and "3. click: failed" in text and "needs the person's OK" in text
            assert '= "Umar"' in text and "sent" not in text.split("Page text")[1]
            assert agent_browser.needs_ok(db, job, {"action": "click", "ref": send}).startswith('Click "Send message"')

            logs, _ = agent_browser.act(db, job, {"action": "console"})
            assert "price widget failed" in logs
            net, _ = agent_browser.act(db, job, {"action": "network"})
            assert "404" in net and "/nope" in net
            with pytest.raises(agent_browser.BrowserError, match="Control"):
                agent_browser.act(db, job, {"action": "press", "key": "rm -rf"})
        finally:
            agent_browser.close(job.id)
