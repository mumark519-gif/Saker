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


def test_complimentary_plan_for_named_email(monkeypatch):
    from app.services import complimentary

    settings = get_settings()
    monkeypatch.setattr(settings, "saker_internal_token", "s3cret-token")
    monkeypatch.setattr(settings, "complimentary_plans", "Owner@Example.com:max, tester@example.com:pro")
    _make_user("owner@example.com", True, PlanTier.free)
    _make_user("paid-max@example.com", True, PlanTier.max)
    c = TestClient(app)
    h = {"X-Saker-Internal-Token": "s3cret-token"}
    # Work asks by email, even before the person has opened Saker Code.
    assert c.get("/api/internal/entitlements", params={"email": "owner@example.com"}, headers=h).json()["plan"] == "max"
    assert c.get("/api/internal/entitlements", params={"email": "tester@example.com"}, headers=h).json()["plan"] == "pro"
    assert c.get("/api/internal/entitlements", params={"email": "paid-max@example.com"}, headers=h).json()["plan"] == "max"
    assert complimentary.complimentary_plan("someone@example.com") is None

    with SessionLocal() as db:
        owner = db.query(User).filter_by(email="owner@example.com").one()
        complimentary.apply(db, owner)
        assert owner.plan == PlanTier.max
        paid = db.query(User).filter_by(email="paid-max@example.com").one()
        monkeypatch.setattr(settings, "complimentary_plans", "paid-max@example.com:pro")
        complimentary.apply(db, paid)
        assert paid.plan == PlanTier.max  # never lowers a plan


def test_work_can_start_checkout_that_returns_to_work(monkeypatch):
    from app.services import payments

    settings = get_settings()
    monkeypatch.setattr(settings, "saker_internal_token", "s3cret-token")
    monkeypatch.setattr(settings, "saker_work_url", "https://work.saker.test")
    monkeypatch.setattr(payments, "configured", lambda: True)
    monkeypatch.setattr(payments, "create_checkout", lambda db, user, plan, interval: {
        "checkout_url": "https://code.saker.test/checkout?_ptxn=txn_1", "plan": plan})
    client = TestClient(app)
    headers = {"X-Saker-Internal-Token": "s3cret-token"}
    body = {"email": "buyer@example.com", "plan": "pro", "interval": "month",
            "return_url": "https://work.saker.test/#/plan?paid=pro"}
    res = client.post("/api/internal/billing/checkout", json=body, headers=headers)
    assert res.status_code == 200, res.text
    url = res.json()["checkout_url"]
    assert url.startswith("https://code.saker.test/checkout?_ptxn=txn_1&plan=pro") and "return=https%3A%2F%2Fwork.saker.test" in url
    # Never back to anywhere else.
    evil = client.post("/api/internal/billing/checkout", json={**body, "return_url": "https://evil.test/x"}, headers=headers)
    assert "evil" not in evil.json()["checkout_url"]
    assert client.post("/api/internal/billing/checkout", json=body).status_code in {401, 403, 404}
