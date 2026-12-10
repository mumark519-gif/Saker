"""Saker Work uses folders connected with Saker Connect, through Code's internal API."""
import uuid

from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import Project, User
from app.services import bridge


def _owner(email: str, verified: bool = True) -> uuid.UUID:
    with SessionLocal() as db:
        user = User(email=email, password_hash="x", name="T", email_verified=verified)
        db.add(user)
        db.commit()
        project = Project(owner_id=user.id, name="Shop site", local_path="/Users/ali/shop")
        db.add(project)
        db.commit()
        return project.id


def test_work_lists_and_uses_connected_folders_only_for_their_owner(monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", "s3cret-token")
    folder = _owner(f"ali-{uuid.uuid4().hex[:6]}@example.com")
    with SessionLocal() as db:
        email = db.query(User).join(Project, Project.owner_id == User.id).filter(Project.id == folder).one().email
    other = _owner(f"sara-{uuid.uuid4().hex[:6]}@example.com")
    monkeypatch.setattr(bridge, "online_info", lambda pid: {"at": 1} if pid == folder else None)
    calls = []
    monkeypatch.setattr(bridge, "call", lambda pid, op, args, timeout=None: calls.append((pid, op, args, timeout)) or {"ok": op})
    client, h = TestClient(app), {"X-Saker-Internal-Token": "s3cret-token"}

    assert client.get("/api/internal/computer/folders", params={"email": email}).status_code in {401, 422}
    listed = client.get("/api/internal/computer/folders", params={"email": email}, headers=h).json()["folders"]
    assert listed == [{"id": str(folder), "name": "Shop site", "path": "/Users/ali/shop", "online": True}]

    read = client.post("/api/internal/computer/call", headers=h, json={"email": email, "folder_id": str(folder), "op": "read", "args": {"path": "index.html"}})
    assert read.status_code == 200 and read.json() == {"result": {"ok": "read"}}
    ran = client.post("/api/internal/computer/call", headers=h, json={"email": email, "folder_id": str(folder), "op": "exec",
                                                                        "args": {"command": "npm test", "timeout": 9999}})
    assert ran.status_code == 200 and calls[-1][2] == {"command": "npm test", "timeout": 280} and calls[-1][3] == bridge.EXEC_TIMEOUT

    assert client.post("/api/internal/computer/call", headers=h, json={"email": email, "folder_id": str(other), "op": "read",
                                                                        "args": {"path": "x"}}).status_code == 404  # someone else's
    assert client.post("/api/internal/computer/call", headers=h, json={"email": email, "folder_id": str(folder), "op": "delete",
                                                                        "args": {"path": "x"}}).status_code == 422  # not allowed
    assert len(calls) == 2
