"""Share a chat as a read-only link; stop sharing and the link stops working."""

import uuid

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import Conversation, Message

client = TestClient(app)


def _auth_headers() -> tuple[dict[str, str], str]:
    email = f"share-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Sh"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    me = client.get("/api/auth/me").json()
    return {"X-CSRF-Token": login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""}, me.get("id")


def test_share_read_and_unshare():
    h, uid = _auth_headers()
    with SessionLocal() as db:
        c = Conversation(user_id=uuid.UUID(uid), title="Fix login")
        db.add(c)
        db.flush()
        db.add(Message(conversation_id=c.id, role="user", content="Why does login fail?\n\nAttachments:\n- .saker/uploads/x.png", meta={}))
        db.add(Message(conversation_id=c.id, role="assistant", content="The cookie is set on the wrong domain.", meta={}))
        db.commit()
        cid = str(c.id)
    r = client.post(f"/api/ai/conversations/{cid}/share", headers=h)
    assert r.status_code == 200 and r.json()["path"].startswith("/share/")
    token = r.json()["token"]
    assert client.post(f"/api/ai/conversations/{cid}/share", headers=h).json()["token"] == token  # same link
    anon = TestClient(app)
    shared = anon.get(f"/api/ai/shared/{token}")
    assert shared.status_code == 200
    body = shared.json()
    assert body["title"] == "Fix login" and body["messages"][0]["content"] == "Why does login fail?"
    assert "uploads" not in str(body)
    assert client.delete(f"/api/ai/conversations/{cid}/share", headers=h).json() == {"ok": True}
    assert anon.get(f"/api/ai/shared/{token}").status_code == 404
    other = TestClient(app)
    other.post("/api/auth/register", json={"email": f"o-{uuid.uuid4().hex[:6]}@example.com", "password": "Password123!", "name": "O"})
    assert other.post(f"/api/ai/conversations/{cid}/share").status_code in (401, 403, 404)
