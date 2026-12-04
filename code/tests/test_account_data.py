"""People can download and permanently delete their Saker Code data, here or from Saker Work."""
import uuid

from fastapi.testclient import TestClient

import app.db as db_mod
from app.config import get_settings
from app.main import app
from app.models import McpServer, Project, Subscription, User
from app.services import payments


def _me(client):
    return client.get("/api/auth/me").json()


def test_export_has_data_but_no_secrets(auth_client):
    me = _me(auth_client)
    with db_mod.SessionLocal() as db:
        user = db.query(User).filter(User.email == me["email"]).one()
        db.add(McpServer(user_id=user.id, name="notes", transport="http", url="https://x.example/mcp",
                         secrets_encrypted="ENCRYPTED-SECRET", tools=[{"name": "search"}], resources=[], prompts=[]))
        db.commit()
    res = auth_client.get("/api/auth/export")
    assert res.status_code == 200
    body = res.json()
    assert body["profile"]["email"] == me["email"]
    assert body["tool_servers"][0]["name"] == "notes"
    assert "ENCRYPTED-SECRET" not in res.text and "password" not in res.text.lower()


def test_delete_needs_the_email_and_removes_everything(auth_client):
    me = _me(auth_client)
    with db_mod.SessionLocal() as db:
        user = db.query(User).filter(User.email == me["email"]).one()
        db.add(Project(owner_id=user.id, name="P", description=""))
        db.commit()
    assert auth_client.request("DELETE", "/api/auth/me", json={"confirm_email": "wrong@example.com"}).status_code == 400
    assert auth_client.request("DELETE", "/api/auth/me", json={"confirm_email": me["email"].upper()}).status_code == 200
    with db_mod.SessionLocal() as db:
        assert db.query(User).filter(User.email == me["email"]).first() is None
        assert db.query(Project).count() == 0


def test_paid_plan_is_cancelled_before_deleting_and_failure_deletes_nothing(auth_client, monkeypatch):
    me = _me(auth_client)
    s = get_settings()
    monkeypatch.setattr(s, "billing_provider", "paddle")
    monkeypatch.setattr(s, "paddle_api_key", "k")
    with db_mod.SessionLocal() as db:
        user = db.query(User).filter(User.email == me["email"]).one()
        sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
        if sub is None:
            sub = Subscription(user_id=user.id)
            db.add(sub)
        sub.provider, sub.provider_subscription_id, sub.status = "paddle", "sub_9", "active"
        db.commit()

    def fail(subscription_id):
        raise payments.BillingError("down")

    monkeypatch.setattr(payments, "cancel_now", fail)
    assert auth_client.request("DELETE", "/api/auth/me", json={"confirm_email": me["email"]}).status_code == 409
    with db_mod.SessionLocal() as db:
        assert db.query(User).filter(User.email == me["email"]).first() is not None
    cancelled = []
    monkeypatch.setattr(payments, "cancel_now", cancelled.append)
    assert auth_client.request("DELETE", "/api/auth/me", json={"confirm_email": me["email"]}).status_code == 200
    assert cancelled == ["sub_9"]


def test_saker_work_can_export_and_delete_by_email(monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", "tok")
    email = f"w-{uuid.uuid4().hex[:6]}@example.com"
    with db_mod.SessionLocal() as db:
        db.add(User(email=email, password_hash="x", name="W", email_verified=True))
        db.commit()
    c = TestClient(app)
    h = {"X-Saker-Internal-Token": "tok"}
    assert c.get("/api/internal/accounts/export", params={"email": email}, headers=h).json()["found"] is True
    assert c.post("/api/internal/accounts/delete", json={"email": email}, headers=h).json()["deleted"] is True
    assert c.post("/api/internal/accounts/delete", json={"email": email}, headers=h).json()["deleted"] is False
    assert c.post("/api/internal/accounts/delete", json={"email": email}).status_code == 401
