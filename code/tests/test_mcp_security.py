"""MCP policy, process isolation, remote HTTP sessions and plan limits."""

from __future__ import annotations

import json
import os
import shlex
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import app.db as db_mod
import pytest
from app.config import get_settings
from app.models import PlanTier, User
from app.services import mcp_policy
from app.services.mcp_runner import (
    call_mcp_tool,
    call_stdio_tool,
    probe_http,
    probe_server,
    probe_stdio,
)

FAKE = str(Path(__file__).resolve().parent / "mcp_fake_server.py")
CMD = shlex.join([sys.executable, FAKE])


@pytest.fixture()
def settings(monkeypatch):
    s = get_settings()
    for key in ("mcp_stdio_mode", "mcp_stdio_allowlist", "mcp_allow_private_urls", "app_env"):
        monkeypatch.setattr(s, key, getattr(s, key))
    return s


def _set_plan(plan: PlanTier) -> None:
    with db_mod.SessionLocal() as db:
        for u in db.query(User).all():
            u.plan = plan
        db.commit()


# ---- policy -------------------------------------------------------------------------------


def test_stdio_off_by_default_in_production(settings):
    settings.app_env = "production"
    settings.mcp_stdio_mode = ""
    assert mcp_policy.stdio_mode() == "off"
    result = probe_stdio(CMD, timeout=10)
    assert result.status == "disconnected"
    assert "turned off" in result.note


def test_allowlist_needs_exact_command(settings):
    settings.mcp_stdio_mode = "allowlist"
    settings.mcp_stdio_allowlist = f"npx -y @modelcontextprotocol/server-memory; {CMD}"
    assert probe_stdio(CMD, timeout=10).status == "connected"
    extra = probe_stdio(CMD + " --extra", timeout=10)
    assert extra.status == "disconnected"
    assert "approved list" in extra.note
    with pytest.raises(mcp_policy.McpPolicyError):
        mcp_policy.check_stdio_command("bash -c 'cat /etc/passwd'")


def test_blocked_env_vars():
    with pytest.raises(mcp_policy.McpPolicyError):
        mcp_policy.clean_env({"LD_PRELOAD": "/tmp/x.so"})
    with pytest.raises(mcp_policy.McpPolicyError):
        mcp_policy.clean_env({"NODE_OPTIONS": "--require /tmp/x.js"})
    assert mcp_policy.clean_env({"GITHUB_TOKEN": "abc"}) == {"GITHUB_TOKEN": "abc"}


def test_headers_are_checked():
    assert mcp_policy.clean_headers({"Authorization": "Bearer x"}) == {"Authorization": "Bearer x"}
    with pytest.raises(mcp_policy.McpPolicyError):
        mcp_policy.clean_headers({"Host": "evil"})
    with pytest.raises(mcp_policy.McpPolicyError):
        mcp_policy.clean_headers({"X-Key": "a\r\nInjected: 1"})


def test_private_urls_refused_in_production(settings):
    settings.app_env = "production"
    settings.mcp_allow_private_urls = False
    for url in (
        "https://127.0.0.1/mcp",
        "https://169.254.169.254/latest",
        "https://10.0.0.5/mcp",
        "https://[::1]/mcp",
        "https://localhost/mcp",
    ):
        with pytest.raises(mcp_policy.McpPolicyError):
            mcp_policy.check_url(url)
    with pytest.raises(mcp_policy.McpPolicyError):
        mcp_policy.check_url("http://example.com/mcp")  # must be https
    with pytest.raises(mcp_policy.McpPolicyError):
        mcp_policy.check_url("https://user:pass@example.com/mcp")


def test_server_names():
    assert mcp_policy.check_server_name("linear_prod-2") == "linear_prod-2"
    for bad in ("has space", "a:b", "", "x" * 41):
        with pytest.raises(mcp_policy.McpPolicyError):
            mcp_policy.check_server_name(bad)


# ---- stdio isolation ----------------------------------------------------------------------


def test_stdio_does_not_inherit_api_secrets(settings, monkeypatch):
    settings.mcp_stdio_mode = "open"
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_should_not_leak")
    out = call_stdio_tool(CMD, "env", {}, timeout=10, env={"MY_TOKEN": "t"})
    assert out["ok"], out
    data = json.loads(out["result"]["content"][0]["text"])
    assert "STRIPE_SECRET_KEY" not in data["keys"]
    assert "APP_SECRET_KEY" not in data["keys"]
    assert "MY_TOKEN" in data["keys"]
    assert "saker-mcp-" in data["cwd"]
    assert not os.path.exists(data["cwd"])  # temp dir removed after the call


def test_stdio_timeout_is_enforced(settings):
    settings.mcp_stdio_mode = "open"
    started = time.monotonic()
    out = call_stdio_tool(CMD, "hang", {}, timeout=2)
    assert not out["ok"]
    assert "too long" in out["error"]
    assert time.monotonic() - started < 8


def test_server_to_client_requests_are_refused(settings):
    settings.mcp_stdio_mode = "open"
    out = call_stdio_tool(CMD, "ask_client", {}, timeout=10)
    assert out["ok"], out
    assert out["result"]["content"][0]["text"] == "refused"


def test_missing_program_is_explained(settings):
    settings.mcp_stdio_mode = "open"
    result = probe_stdio("definitely-not-a-real-program-xyz", timeout=5)
    assert result.status == "disconnected"
    assert "Couldn't find the program" in result.note


# ---- streamable HTTP ----------------------------------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    sessions: set[str] = set()

    def log_message(self, *args):  # noqa: ANN002
        pass

    def _send(self, code: int, body: dict | None = None, *, sse: bool = False, headers: dict | None = None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if body is None:
            self.send_header("content-length", "0")
            self.end_headers()
            return
        if sse:
            raw = (
                "event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "method": "notifications/progress"}) + "\n\n"
                "event: message\ndata: " + json.dumps(body) + "\n\n"
            ).encode()
            self.send_header("content-type", "text/event-stream")
        else:
            raw = json.dumps(body).encode()
            self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_DELETE(self):  # noqa: N802
        self.sessions.discard(self.headers.get("mcp-session-id") or "")
        self._send(200, None)

    def do_POST(self):  # noqa: N802
        if self.headers.get("authorization") != "Bearer good":
            return self._send(401, {"error": "no"})
        msg = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)))
        method, req_id = msg.get("method"), msg.get("id")
        if method == "initialize":
            self.sessions.add("s-123")
            return self._send(
                200,
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "t"}},
                },
                headers={"mcp-session-id": "s-123"},
            )
        if self.headers.get("mcp-session-id") not in self.sessions:
            return self._send(400, {"error": "missing session"})
        if req_id is None:
            return self._send(202, None)
        if method == "tools/list":
            cursor = (msg.get("params") or {}).get("cursor")
            if not cursor:
                return self._send(200, {"jsonrpc": "2.0", "id": req_id, "result": {"tools": [{"name": "a"}], "nextCursor": "p2"}})
            return self._send(200, {"jsonrpc": "2.0", "id": req_id, "result": {"tools": [{"name": "b"}]}})
        if method == "tools/call":
            args = (msg.get("params") or {}).get("arguments") or {}
            result = {"content": [{"type": "text", "text": f"hi {args.get('who')}"}]}
            return self._send(200, {"jsonrpc": "2.0", "id": req_id, "result": result}, sse=True)
        return self._send(200, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "nope"}})


@pytest.fixture()
def http_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/mcp"
    server.shutdown()


def test_http_session_headers_and_pagination(settings, http_server):
    settings.app_env = "development"
    result = probe_http(http_server, headers={"Authorization": "Bearer good"})
    assert result.status == "connected", result.note
    assert [t["name"] for t in result.tools] == ["a", "b"]
    out = call_mcp_tool(
        transport="http", command=None, url=http_server, tool_name="a", arguments={"who": "you"},
        env={"Authorization": "Bearer good"},
    )
    assert out["ok"], out
    assert out["result"]["content"][0]["text"] == "hi you"


def test_http_bad_key_is_explained(settings, http_server):
    settings.app_env = "development"
    result = probe_server(transport="http", command=None, url=http_server, env={"Authorization": "Bearer bad"})
    assert result.status == "needs_auth"
    assert "didn't accept" in result.note


def test_http_private_address_blocked_in_production(settings, http_server):
    settings.app_env = "production"
    settings.mcp_allow_private_urls = False
    result = probe_http(http_server, headers={"Authorization": "Bearer good"})
    assert result.status == "disconnected"


# ---- API ----------------------------------------------------------------------------------


def _end_trials() -> None:
    from datetime import datetime, timedelta, timezone

    with db_mod.SessionLocal() as db:
        for u in db.query(User).all():
            u.created_at = datetime.now(timezone.utc) - timedelta(days=30)
        db.commit()


def test_an_ended_trial_cannot_add_servers(auth_client):
    _end_trials()
    res = auth_client.post("/api/mcp/servers", json={"name": "demo", "transport": "http", "url": "https://example.com/mcp"})
    assert res.status_code == 403
    policy = auth_client.get("/api/mcp/policy").json()
    assert policy["plan_allows"] is False


def test_api_validates_and_resets_status(auth_client, settings):
    _set_plan(PlanTier.pro)
    settings.mcp_stdio_mode = "open"
    bad = auth_client.post("/api/mcp/servers", json={"name": "has space", "transport": "stdio", "command": CMD})
    assert bad.status_code == 400
    bad_env = auth_client.post(
        "/api/mcp/servers", json={"name": "x", "transport": "stdio", "command": CMD, "secrets": {"LD_PRELOAD": "a"}}
    )
    assert bad_env.status_code == 400

    res = auth_client.post(
        "/api/mcp/servers", json={"name": "fake", "transport": "stdio", "command": CMD, "secrets": {"TOKEN": "v"}}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["secret_names"] == ["TOKEN"]
    assert "v" not in json.dumps(body["secret_names"])
    sid = body["id"]

    dup = auth_client.post("/api/mcp/servers", json={"name": "fake", "transport": "stdio", "command": CMD})
    assert dup.status_code == 400

    probe = auth_client.post(f"/api/mcp/servers/{sid}/probe").json()
    assert probe["status"] == "connected", probe
    call = auth_client.post(f"/api/mcp/servers/{sid}/call", json={"name": "echo", "arguments": {"message": "yo"}})
    assert call.status_code == 200 and "echo:yo" in json.dumps(call.json())

    # Changing the command means the old tool list no longer applies.
    upd = auth_client.patch(f"/api/mcp/servers/{sid}", json={"command": CMD + " "}).json()
    assert upd["status"] == "disconnected" and upd["tools"] == []

    off = auth_client.patch(f"/api/mcp/servers/{sid}", json={"enabled": False}).json()
    assert off["status"] == "disabled"


def test_api_refuses_commands_when_stdio_off(auth_client, settings):
    _set_plan(PlanTier.pro)
    settings.mcp_stdio_mode = "off"
    res = auth_client.post("/api/mcp/servers", json={"name": "fake", "transport": "stdio", "command": CMD})
    assert res.status_code == 400
    assert "turned off" in res.json()["detail"]
    assert auth_client.get("/api/mcp/policy").json()["stdio"] == "off"


def test_agent_skips_mcp_on_free_plan(auth_client, settings):
    from app.agent.engine import _execute_mcp_tool, _mcp_tool_specs

    _set_plan(PlanTier.pro)
    settings.mcp_stdio_mode = "open"
    sid = auth_client.post("/api/mcp/servers", json={"name": "fake", "transport": "stdio", "command": CMD}).json()["id"]
    assert auth_client.post(f"/api/mcp/servers/{sid}/probe").json()["status"] == "connected"
    with db_mod.SessionLocal() as db:
        user = db.query(User).first()
        assert any(s["name"] == "mcp:fake:echo" for s in _mcp_tool_specs(db, user.id))
        user.plan = PlanTier.free
        db.commit()
    _end_trials()
    with db_mod.SessionLocal() as db:
        user = db.query(User).first()
        assert _mcp_tool_specs(db, user.id) == []
        assert not _execute_mcp_tool(db, user.id, "mcp:fake:echo", {"message": "x"})["ok"]


# ---- legacy HTTP+SSE ----------------------------------------------------------------------


def _legacy_server():
    import queue as q

    current: dict = {}

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # noqa: ANN002
            pass

        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            outbox: q.Queue = q.Queue()
            current["q"] = outbox  # newest stream gets the replies
            self.wfile.write(b"event: endpoint\ndata: /messages?session=1\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = outbox.get(timeout=5)
                except q.Empty:
                    return
                self.wfile.write(("event: message\ndata: " + json.dumps(msg) + "\n\n").encode())
                self.wfile.flush()

        def do_POST(self):  # noqa: N802
            msg = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)))
            self.send_response(202)
            self.send_header("content-length", "0")
            self.end_headers()
            method, req_id = msg.get("method"), msg.get("id")
            outbox = current["q"]
            if req_id is None:
                return
            if method == "initialize":
                outbox.put({"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}}})
            elif method == "tools/list":
                outbox.put({"jsonrpc": "2.0", "id": req_id, "result": {"tools": [{"name": "legacy"}]}})
            elif method == "tools/call":
                outbox.put({"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": "old school"}]}})

    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_legacy_sse_transport(settings):
    settings.app_env = "development"
    server = _legacy_server()
    url = f"http://127.0.0.1:{server.server_address[1]}/sse"
    try:
        result = probe_server(transport="sse", command=None, url=url, timeout=5)
        assert result.status == "connected", result.note
        assert [t["name"] for t in result.tools] == ["legacy"]
        out = call_mcp_tool(transport="sse", command=None, url=url, tool_name="legacy", arguments={}, timeout=5)
        assert out["ok"], out
        assert out["result"]["content"][0]["text"] == "old school"
    finally:
        server.shutdown()
