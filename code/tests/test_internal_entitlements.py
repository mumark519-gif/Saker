from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import PlanTier, User


def _make_user(email: str, verified: bool, plan: PlanTier) -> None:
    with SessionLocal() as db:
        db.add(User(email=email, password_hash="x", name="T", email_verified=verified, plan=plan))
        db.commit()


def test_disabled_without_token(monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", "")
    r = TestClient(app).get("/api/internal/entitlements", params={"email": "a@example.com"})
    assert r.status_code == 404


def test_requires_matching_token(monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", "s3cret-token")
    r = TestClient(app).get("/api/internal/entitlements", params={"email": "a@example.com"},
                            headers={"X-Saker-Internal-Token": "wrong"})
    assert r.status_code == 401


def test_returns_plan_only_for_verified_email(monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", "s3cret-token")
    _make_user("paid-verified@example.com", True, PlanTier.pro)
    _make_user("paid-unverified@example.com", False, PlanTier.max)
    c = TestClient(app)
    h = {"X-Saker-Internal-Token": "s3cret-token"}
    assert c.get("/api/internal/entitlements", params={"email": "Paid-Verified@example.com"}, headers=h).json()["plan"] == "pro"
    assert c.get("/api/internal/entitlements", params={"email": "paid-unverified@example.com"}, headers=h).json()["plan"] == "free"
    assert c.get("/api/internal/entitlements", params={"email": "nobody@example.com"}, headers=h).json()["plan"] == "free"
