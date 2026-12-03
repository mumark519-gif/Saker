"""End-to-end sign-in (OAuth 2.1 + PKCE + dynamic registration) against a fake MCP service."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import app.db as db_mod
import httpx
import pytest
from app.models import McpServer, PlanTier, User
from app.services import mcp_oauth


class FakeService:
    """One host playing MCP server (/mcp) and authorization server (/auth/*)."""

    def __init__(self, *, dcr: bool = True):
        self.dcr = dcr
        self.codes: dict[str, dict] = {}
        self.access: set[str] = set()
        self.refresh: dict[str, int] = {}
        self.counter = 0
        self.token_requests: list[dict] = []
        svc = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # noqa: ANN002
                pass

            def _json(self, code, body, headers=None):
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):  # noqa: N802
                base = svc.base
                path = urlparse(self.path).path
                if path == "/.well-known/oauth-protected-resource/mcp":
                    return self._json(200, {"resource": base + "/mcp", "authorization_servers": [base + "/auth"]})
                if path == "/.well-known/oauth-authorization-server/auth":
                    meta = {
                        "issuer": base + "/auth",
                        "authorization_endpoint": base + "/auth/authorize",
                        "token_endpoint": base + "/auth/token",
                        "code_challenge_methods_supported": ["S256"],
                    }
                    if svc.dcr:
                        meta["registration_endpoint"] = base + "/auth/register"
                    return self._json(200, meta)
                if path == "/auth/authorize":
                    q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                    svc.counter += 1
                    code = f"code-{svc.counter}"
                    svc.codes[code] = q
                    self.send_response(302)
                    self.send_header("location", q["redirect_uri"] + "?" + urlencode({"code": code, "state": q["state"]}))
                    self.send_header("content-length", "0")
                    self.end_headers()
                    return
                self._json(404, {})

            def do_POST(self):  # noqa: N802
                path = urlparse(self.path).path
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                if path == "/auth/register":
                    body = json.loads(raw)
                    assert body["token_endpoint_auth_method"] == "none"
                    return self._json(201, {"client_id": "saker-client", "redirect_uris": body["redirect_uris"]})
                if path == "/auth/token":
                    form = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
                    svc.token_requests.append(form)
                    if form.get("resource") != svc.base + "/mcp":
                        return self._json(400, {"error": "invalid_target"})
                    if form["grant_type"] == "authorization_code":
                        req = svc.codes.pop(form["code"], None)
                        challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                        if not req or req["code_challenge"] != challenge or req["client_id"] != form["client_id"]:
                            return self._json(400, {"error": "invalid_grant"})
                    elif form["grant_type"] == "refresh_token":
                        if form["refresh_token"] not in svc.refresh:
                            return self._json(400, {"error": "invalid_grant"})
                        svc.refresh.pop(form["refresh_token"])  # rotation
                    svc.counter += 1
                    at, rt = f"at-{svc.counter}", f"rt-{svc.counter}"
                    svc.access.add(at)
                    svc.refresh[rt] = 1
                    return self._json(200, {"access_token": at, "refresh_token": rt, "token_type": "Bearer", "expires_in": 3600})
                if path == "/mcp":
                    token = (self.headers.get("authorization") or "").removeprefix("Bearer ")
                    if token not in svc.access:
                        meta = svc.base + "/.well-known/oauth-protected-resource/mcp"
                        return self._json(401, {"error": "unauthorized"}, {"www-authenticate": f'Bearer resource_metadata="{meta}"'})
                    msg = json.loads(raw)
                    if msg.get("id") is None:
                        self.send_response(202)
                        self.send_header("content-length", "0")
                        self.end_headers()
                        return
                    if msg["method"] == "initialize":
                        result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}
                    elif msg["method"] == "tools/list":
                        result = {"tools": [{"name": "whoami"}]}
                    else:
                        result = {"content": [{"type": "text", "text": f"token {token}"}]}
                    return self._json(200, {"jsonrpc": "2.0", "id": msg["id"], "result": result})
                self._json(404, {})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


@pytest.fixture()
def service():
    svc = FakeService()
    yield svc
    svc.close()


@pytest.fixture()
def pro(auth_client):
    with db_mod.SessionLocal() as db:
        for u in db.query(User).all():
            u.plan = PlanTier.pro
        db.commit()
    return auth_client


def _sign_in(client, sid: str) -> httpx.Response:
    """Start sign-in, let the fake service 'approve', and follow back to Saker's callback."""
    start = client.post(f"/api/mcp/servers/{sid}/oauth/start", json={})
    assert start.status_code == 200, start.text
    url = start.json()["authorize_url"]
    q = parse_qs(urlparse(url).query)
    assert q["code_challenge_method"] == ["S256"]
    assert q["resource"][0].endswith("/mcp")
    approved = httpx.get(url, follow_redirects=False)
    callback = urlparse(approved.headers["location"])
    assert callback.path == "/api/mcp/oauth/callback"
    return client.get(f"{callback.path}?{callback.query}", follow_redirects=False)


def test_full_sign_in_flow(pro, service):
    created = pro.post("/api/mcp/servers", json={"name": "svc", "transport": "http", "url": service.base + "/mcp"})
    assert created.status_code == 200, created.text
    sid = created.json()["id"]

    # Before sign-in the server says it needs it.
    probe = pro.post(f"/api/mcp/servers/{sid}/probe").json()
    assert probe["status"] == "needs_auth"

    back = _sign_in(pro, sid)
    assert back.status_code == 303
    assert "mcp_connected=svc" in back.headers["location"]

    server = next(s for s in pro.get("/api/mcp/servers").json()["servers"] if s["id"] == sid)
    assert server["status"] == "connected"
    assert server["sign_in"]["signed_in"] is True
    assert "access_token" not in json.dumps(server)  # tokens never leave the server
    assert [t["name"] for t in server["tools"]] == ["whoami"]

    call = pro.post(f"/api/mcp/servers/{sid}/call", json={"name": "whoami", "arguments": {}})
    assert call.status_code == 200
    assert "token at-" in json.dumps(call.json())


def test_expired_token_is_refreshed_and_rotated(pro, service):
    sid = pro.post("/api/mcp/servers", json={"name": "svc", "transport": "http", "url": service.base + "/mcp"}).json()["id"]
    _sign_in(pro, sid)
    with db_mod.SessionLocal() as db:
        row = db.get(McpServer, __import__("uuid").UUID(sid))
        data = mcp_oauth.load(row)
        old_refresh = data["refresh_token"]
        data["expires_at"] = time.time() - 10
        mcp_oauth.save(row, data)
        db.commit()
    assert pro.post(f"/api/mcp/servers/{sid}/probe").json()["status"] == "connected"
    with db_mod.SessionLocal() as db:
        data = mcp_oauth.load(db.get(McpServer, __import__("uuid").UUID(sid)))
        assert data["refresh_token"] != old_refresh
        assert data["expires_at"] > time.time()
    assert service.token_requests[-1]["grant_type"] == "refresh_token"


def test_revoked_token_marks_server_needs_sign_in(pro, service):
    sid = pro.post("/api/mcp/servers", json={"name": "svc", "transport": "http", "url": service.base + "/mcp"}).json()["id"]
    _sign_in(pro, sid)
    service.access.clear()
    service.refresh.clear()
    out = pro.post(f"/api/mcp/servers/{sid}/call", json={"name": "whoami", "arguments": {}})
    assert out.status_code == 502
    server = next(s for s in pro.get("/api/mcp/servers").json()["servers"] if s["id"] == sid)
    assert server["status"] == "needs_auth"
    assert server["sign_in"]["signed_in"] is False


def test_callback_requires_the_same_saker_account(pro, service, client):
    sid = pro.post("/api/mcp/servers", json={"name": "svc", "transport": "http", "url": service.base + "/mcp"}).json()["id"]
    url = pro.post(f"/api/mcp/servers/{sid}/oauth/start", json={}).json()["authorize_url"]
    loc = urlparse(httpx.get(url, follow_redirects=False).headers["location"])
    pro.cookies.clear()
    back = pro.get(f"{loc.path}?{loc.query}", follow_redirects=False)
    assert back.status_code == 303 and "mcp_error" in back.headers["location"]


def test_bad_state_and_cancel(pro, service):
    bad = pro.get("/api/mcp/oauth/callback?state=nope&code=x", follow_redirects=False)
    assert "mcp_error" in bad.headers["location"]
    sid = pro.post("/api/mcp/servers", json={"name": "svc", "transport": "http", "url": service.base + "/mcp"}).json()["id"]
    url = pro.post(f"/api/mcp/servers/{sid}/oauth/start", json={}).json()["authorize_url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    cancel = pro.get(f"/api/mcp/oauth/callback?state={state}&error=access_denied", follow_redirects=False)
    assert "cancelled" in cancel.headers["location"]
    # A forged state for the same server fails.
    forged = pro.get(f"/api/mcp/oauth/callback?state={sid}.forged&code=code-1", follow_redirects=False)
    assert "mcp_error" in forged.headers["location"]


def test_sign_out(pro, service):
    sid = pro.post("/api/mcp/servers", json={"name": "svc", "transport": "http", "url": service.base + "/mcp"}).json()["id"]
    _sign_in(pro, sid)
    out = pro.post(f"/api/mcp/servers/{sid}/oauth/sign-out").json()
    assert out["sign_in"]["signed_in"] is False and out["status"] == "disconnected"
    assert pro.post(f"/api/mcp/servers/{sid}/probe").json()["status"] == "needs_auth"


def test_service_without_registration_needs_client_id(pro):
    svc = FakeService(dcr=False)
    try:
        sid = pro.post("/api/mcp/servers", json={"name": "svc", "transport": "http", "url": svc.base + "/mcp"}).json()["id"]
        res = pro.post(f"/api/mcp/servers/{sid}/oauth/start", json={})
        assert res.status_code == 200
        assert res.json()["needs_client_id"] is True
        assert "/api/mcp/oauth/callback" in res.json()["message"]
        ok = pro.post(f"/api/mcp/servers/{sid}/oauth/start", json={"client_id": "saker-client"})
        assert ok.status_code == 200
        assert "client_id=saker-client" in ok.json()["authorize_url"]
    finally:
        svc.close()


def test_changing_address_clears_sign_in(pro, service):
    sid = pro.post("/api/mcp/servers", json={"name": "svc", "transport": "http", "url": service.base + "/mcp"}).json()["id"]
    _sign_in(pro, sid)
    upd = pro.patch(f"/api/mcp/servers/{sid}", json={"url": service.base + "/other"}).json()
    assert upd["sign_in"]["signed_in"] is False


def test_helpers():
    assert mcp_oauth.canonical_resource("HTTPS://Example.COM/mcp/") == "https://example.com/mcp"
    assert mcp_oauth.canonical_resource("https://example.com/") == "https://example.com"
    parsed = mcp_oauth.parse_www_authenticate('Bearer error="invalid_token", resource_metadata="https://x/.well-known/oauth-protected-resource", scope=read')
    assert parsed["resource_metadata"].startswith("https://x/") and parsed["scope"] == "read"
