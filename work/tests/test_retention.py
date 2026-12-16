"""Delete old chats and tasks automatically (Settings → Privacy and data)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Chat, Conversation, WorkJob
from app.services import retention

client = TestClient(app)


def _register(username: str) -> dict[str, str]:
    client.post("/register", json={"username": username, "password": "testpassword"})
    token = client.post("/login", data={"username": username, "password": "testpassword"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_setting_is_saved_and_checked():
    headers = _register("retention_owner")
    assert client.get("/preferences/retention", headers=headers).json() == {"days": None, "choices": [30, 90, 180, 365]}
    assert client.put("/preferences/retention", json={"days": 7}, headers=headers).status_code == 422
    assert client.put("/preferences/retention", json={"days": 30}, headers=headers).json() == {"days": 30}
    assert client.get("/preferences/retention", headers=headers).json()["days"] == 30
    assert client.put("/preferences/retention", json={"days": None}, headers=headers).json() == {"days": None}


def test_old_chats_and_tasks_go_and_the_rest_stay():
    headers = _register("retention_purge")
    project = client.post("/projects", headers=headers, json={"name": "Retention", "description": ""})
    assert project.status_code in {200, 201}, project.text
    project_id = project.json()["id"]
    client.put("/preferences/retention", json={"days": 30}, headers=headers)
    now = datetime.now(timezone.utc)
    old = (now - timedelta(days=45)).replace(tzinfo=None)
    recent = (now - timedelta(days=3)).replace(tzinfo=None)

    def job(status="completed", starred=False, when=old):
        row = WorkJob(id=uuid4().hex, username="retention_purge", project_id=project_id, goal="x", status=status,
                      starred=starred, created_at=when, updated_at=when)
        return row

    with SessionLocal() as db:
        gone, fresh, star, running = job(), job(when=recent), job(starred=True), job(status="running")
        db.add_all([gone, fresh, star, running])
        old_chat = Chat(username="retention_purge", title="old", created_at=old)
        busy_chat = Chat(username="retention_purge", title="still used", created_at=old)
        db.add_all([old_chat, busy_chat])
        db.flush()
        db.add(Conversation(username="retention_purge", chat_id=busy_chat.id, role="user", message="hi", created_at=recent))
        other = WorkJob(id=uuid4().hex, username="retention_owner", project_id=project_id, goal="x", status="completed",
                        created_at=old, updated_at=old)
        db.add(other)
        db.commit()
        ids = {k: v.id for k, v in {"gone": gone, "fresh": fresh, "star": star, "running": running, "other": other}.items()}
        chats = (old_chat.id, busy_chat.id)

    with SessionLocal() as db:
        assert retention.purge(db, now) >= 2
        left = {j.id for j in db.query(WorkJob).filter(WorkJob.id.in_(ids.values())).all()}
        assert ids["gone"] not in left
        assert {ids["fresh"], ids["star"], ids["running"], ids["other"]} <= left  # someone who didn't choose keeps everything
        assert db.get(Chat, chats[0]) is None and db.get(Chat, chats[1]) is not None
