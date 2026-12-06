from datetime import datetime, timedelta, timezone

import pytest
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


def test_new_accounts_get_a_seven_day_trial_then_nothing(monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", "s3cret-token")
    _user("fresh@example.com", age_days=1)
    _user("expired@example.com", age_days=8)
    _user("paying@example.com", plan=PlanTier.pro, age_days=30)
    client, h = TestClient(app), {"X-Saker-Internal-Token": "s3cret-token"}
    fresh = client.get("/api/internal/entitlements", params={"email": "fresh@example.com"}, headers=h).json()
    assert fresh["plan"] == "trial" and fresh["status"] == "trialing" and fresh["trial_ends_at"]
    ended = client.get("/api/internal/entitlements", params={"email": "expired@example.com"}, headers=h).json()
    assert ended == {"plan": "free", "status": "trial_ended", "trial_ends_at": ended["trial_ends_at"]}
    assert client.get("/api/internal/entitlements", params={"email": "paying@example.com"}, headers=h).json()["plan"] == "pro"

    with SessionLocal() as db:
        fresh_user = db.query(User).filter_by(email="fresh@example.com").one()
        expired_user = db.query(User).filter_by(email="expired@example.com").one()
        assert fresh_user.trial_active and not expired_user.trial_active
        assert entitlements.limits_for(fresh_user)["agent_tasks_day"] > 0
        assert entitlements.limits_for(expired_user)["agent_tasks_day"] == 0
        with pytest.raises(PermissionError, match="trial has ended"):
            credits.debit_usage(db, expired_user, model_id="anthropic:claude-haiku-5-5", tokens_in=10, tokens_out=10,
                                idempotency_key="trial-test-1")


def test_the_trial_is_listed_as_a_trial_not_a_free_plan():
    trial = plans.PLAN_CATALOG["free"]
    assert trial["name"] == "Trial" and trial["trial_days"] == 7 and trial["purchasable"] is False
    assert trial["monthly_credits"] <= 15_000 and trial["work_tasks"] <= 5
