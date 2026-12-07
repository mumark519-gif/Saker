"""Usage limits like Claude's: one pool for Work and Code, a 5-hour session and a week."""
from datetime import timedelta

import pytest

from app import db as db_mod
from app.models import CreditTransaction, CreditWallet, PlanTier, User
from app.services import credits, usage_limits
from app.services.plans import PLAN_CATALOG, usage_limits_for


@pytest.fixture()
def db_session():
    with db_mod.SessionLocal() as session:
        yield session


def _user(db, plan=PlanTier.pro, email=None):
    user = User(email=email or f"limits-{plan.value}-{id(db)}@example.com", password_hash="x", plan=plan, email_verified=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _age(db, user, hours):
    """Move all of this person's history back in time."""
    for row in db.query(CreditTransaction).filter_by(user_id=user.id):
        row.created_at = usage_limits._utc(row.created_at) - timedelta(hours=hours)
    wallet = credits.ensure_wallet(db, user)
    wallet.period_start = usage_limits._utc(wallet.period_start) - timedelta(hours=hours)
    db.commit()


def test_every_plan_covers_its_model_cost_when_fully_used():
    for code, plan in PLAN_CATALOG.items():
        price = (plan.get("price_month_cents") or 0) / 100
        if price:
            monthly_model_cost = plan["weekly_usage"] * 4.35 / 10_000
            assert monthly_model_cost < price * 0.95 - 0.5, code  # after the payment fee
    session, weekly = usage_limits_for(PlanTier.max)
    assert (session, weekly) == (5 * usage_limits_for(PlanTier.pro)[0], 5 * usage_limits_for(PlanTier.pro)[1])
    assert usage_limits_for(PlanTier.ultra)[1] == 10 * usage_limits_for(PlanTier.pro)[1]


def test_a_session_starts_with_the_first_use_and_lasts_five_hours(db_session):
    user = _user(db_session)
    assert usage_limits.status(db_session, user)["session"]["resets_at"] is None
    usage_limits.record(db_session, user, 2_000, kind="usage", idempotency_key="s1")
    now = usage_limits.status(db_session, user)
    assert now["session"]["used"] == 2_000 and now["session"]["percent"] == 20 and now["session"]["resets_at"]
    assert now["weekly"]["used"] == 2_000
    _age(db_session, user, 6)  # the session is over; the week isn't
    later = usage_limits.status(db_session, user)
    assert later["session"]["used"] == 0 and later["weekly"]["used"] == 2_000


def test_reaching_the_5_hour_limit_stops_new_work_with_the_reset_time(db_session):
    user = _user(db_session)
    usage_limits.record(db_session, user, 10_500, kind="work_usage", idempotency_key="big")
    with pytest.raises(PermissionError) as stopped:
        credits.require_usage(db_session, user)
    assert "5-hour limit" in str(stopped.value) and "resets at" in str(stopped.value)
    _age(db_session, user, 5.1)
    credits.require_usage(db_session, user)  # a new session


def test_the_weekly_limit_holds_across_sessions(db_session):
    user = _user(db_session)
    for i in range(4):
        usage_limits.record(db_session, user, 9_000, kind="usage", idempotency_key=f"w{i}")
        _age(db_session, user, 6)
    status = usage_limits.status(db_session, user)
    assert status["weekly"]["used"] == 36_000 and status["blocked"] == "weekly"
    assert "weekly limit" in status["message"]


def test_own_keys_and_repeats_never_count(db_session):
    user = _user(db_session)
    usage_limits.record(db_session, user, 9_999, kind="usage", idempotency_key="own", own_key=True)
    usage_limits.record(db_session, user, 1_000, kind="usage", idempotency_key="same")
    usage_limits.record(db_session, user, 1_000, kind="usage", idempotency_key="same")
    assert usage_limits.status(db_session, user)["weekly"]["used"] == 1_000


def test_extra_credits_are_only_spent_after_a_limit(db_session):
    user = _user(db_session)
    wallet = credits.ensure_wallet(db_session, user)
    wallet.balance = 5_000
    db_session.commit()
    usage_limits.record(db_session, user, 9_000, kind="usage", idempotency_key="a")
    assert credits.ensure_wallet(db_session, user).balance == 5_000  # within the limit: extra untouched
    usage_limits.record(db_session, user, 2_000, kind="usage", idempotency_key="b")
    usage_limits.record(db_session, user, 1_000, kind="usage", idempotency_key="c")  # past the limit
    assert credits.ensure_wallet(db_session, user).balance == 4_000
    credits.require_usage(db_session, user)  # extra credits keep them going


def test_old_monthly_wallets_switch_to_limits_once(db_session):
    user = _user(db_session, PlanTier.max)
    db_session.add(CreditWallet(user_id=user.id, balance=340_000, monthly_grant=350_000,
                                period_start=usage_limits._now(), period_end=usage_limits._now() + timedelta(days=30)))
    db_session.commit()
    wallet = credits.ensure_wallet(db_session, user)
    assert wallet.balance == 0 and wallet.monthly_grant == 0
    assert usage_limits.status(db_session, user)["weekly"]["limit"] == 175_000


def test_free_is_a_real_plan_now(db_session):
    user = _user(db_session, PlanTier.free)
    credits.require_usage(db_session, user)
    assert usage_limits.status(db_session, user)["session"]["limit"] == 1_500
