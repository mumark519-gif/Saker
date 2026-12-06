"""Saker Work uses tool servers connected in Saker Code; writes need allow_write."""
import shlex
import sys
from pathlib import Path

from fastapi.testclient import TestClient

import app.db as db_mod
from app.config import get_settings
from app.main import app
from app.models import McpServer, PlanTier, User
from app.services import mcp_policy

FAKE = str(Path(__file__).resolve().parent / "mcp_fake_server.py")
CMD = shlex.join([sys.executable, FAKE])
H = {"X-Saker-Internal-Token": "tok"}


def _setup(monkeypatch, plan=PlanTier.pro, age_days=0):
    s = get_settings()
    monkeypatch.setattr(s, "saker_internal_token", "tok")
    monkeypatch.setattr(s, "mcp_stdio_mode", "open")
    with db_mod.SessionLocal() as db:
        from datetime import datetime, timedelta, timezone

        user = User(email="w@example.com", password_hash="x", name="W", email_verified=True, plan=plan,
                    created_at=datetime.now(timezone.utc) - timedelta(days=age_days))
        db.add(user)
        db.flush()
        db.add(McpServer(user_id=user.id, name="notes", transport="stdio", command=CMD, enabled=True, status="connected",
                         tools=[{"name": "echo", "annotations": {"readOnlyHint": True}}, {"name": "create_page"}],
                         resources=[], prompts=[]))
        db.commit()


def test_lists_servers_with_read_only_flags(monkeypatch):
    _setup(monkeypatch)
    c = TestClient(app)
    out = c.get("/api/internal/mcp/servers", params={"email": "W@example.com"}, headers=H).json()
    tools = {t["name"]: t["read_only"] for t in out["servers"][0]["tools"]}
    assert out["servers"][0]["name"] == "notes" and tools == {"echo": True, "create_page": False}
    assert c.get("/api/internal/mcp/servers", params={"email": "w@example.com"}).status_code == 401


def test_read_runs_write_needs_approval(monkeypatch):
    _setup(monkeypatch)
    c = TestClient(app)
    read = c.post("/api/internal/mcp/call", headers=H,
                  json={"email": "w@example.com", "server": "notes", "tool": "echo", "arguments": {"message": "hi"}}).json()
    assert read["ok"] and "echo:hi" in str(read["result"])
    write = c.post("/api/internal/mcp/call", headers=H,
                   json={"email": "w@example.com", "server": "notes", "tool": "create_page", "arguments": {}}).json()
    assert not write["ok"] and "approval" in write["error"]
    approved = c.post("/api/internal/mcp/call", headers=H, json={
        "email": "w@example.com", "server": "notes", "tool": "create_page", "arguments": {}, "allow_write": True}).json()
    assert approved["ok"]


def test_an_ended_trial_gets_nothing(monkeypatch):
    _setup(monkeypatch, plan=PlanTier.free, age_days=8)
    c = TestClient(app)
    assert c.get("/api/internal/mcp/servers", params={"email": "w@example.com"}, headers=H).json() == {"servers": []}


def test_an_active_trial_gets_its_servers(monkeypatch):
    _setup(monkeypatch, plan=PlanTier.free, age_days=1)
    c = TestClient(app)
    assert c.get("/api/internal/mcp/servers", params={"email": "w@example.com"}, headers=H).json()["servers"][0]["name"] == "notes"


def test_read_only_rules():
    assert mcp_policy.is_read_only({"name": "search_issues"})
    assert mcp_policy.is_read_only({"name": "getPage"})
    assert not mcp_policy.is_read_only({"name": "create_issue"})
    assert not mcp_policy.is_read_only({"name": "list_and_delete", "annotations": {"destructiveHint": True}})
    assert not mcp_policy.is_read_only({"name": "get_x", "annotations": {"readOnlyHint": False}})
    assert mcp_policy.is_read_only({"name": "do_thing", "annotations": {"readOnlyHint": True}})
