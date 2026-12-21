"""Saker has a Free plan (like Claude Free) instead of a 7-day trial."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import PlanTier, User
from app.services import credits, entitlements, plans


def _user(email: str, *, plan=PlanTier.free, age_days: float = 0) -> None:
    with SessionLocal() as db:
        db.add(User(email=email, password_hash="x", name="T", email_verified=True, plan=plan,
                    created_at=datetime.now(timezone.utc) - timedelta(days=age_days)))
        db.commit()


def test_free_accounts_keep_working_with_their_limits(monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", "s3cret-token")
    _user("old-free@example.com", age_days=90)
    _user("paying@example.com", plan=PlanTier.pro, age_days=30)
    client, h = TestClient(app), {"X-Saker-Internal-Token": "s3cret-token"}
    free = client.get("/api/internal/entitlements", params={"email": "old-free@example.com"}, headers=h).json()
    assert free["plan"] == "free" and free["usage"]["session"]["limit"] == 1_000 and free["usage"]["blocked"] is None
    paying = client.get("/api/internal/entitlements", params={"email": "paying@example.com"}, headers=h).json()
    assert paying["plan"] == "pro" and paying["usage"]["weekly"]["limit"] == 29_000
    with SessionLocal() as db:
        user = db.query(User).filter_by(email="old-free@example.com").one()
        assert entitlements.limits_for(user)["agent_tasks_day"] > 0
        credits.debit_usage(db, user, model_id="anthropic:claude-haiku-5-5", tokens_in=10, tokens_out=10,
                            idempotency_key="free-test-1")


def test_free_is_listed_as_a_plan():
    free = plans.PLAN_CATALOG["free"]
    assert free["name"] == "Free" and free["purchasable"] is False and free["price_month_cents"] == 0
    assert free["weekly_usage"] < plans.PLAN_CATALOG["pro"]["weekly_usage"]
