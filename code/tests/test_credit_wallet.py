from datetime import timedelta

import pytest

from app import db as db_mod

from app.models import CreditTransaction, PlanTier, User
from app.services import credits
from app.services.plans import monthly_credits_for


@pytest.fixture()
def db_session():
    with db_mod.SessionLocal() as session:
        yield session


def _user(db, plan=PlanTier.free):
    user = User(email=f"wallet-{plan.value}@example.com", password_hash="x", plan=plan, email_verified=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_a_bigger_plan_tops_up_right_away(db_session):
    user = _user(db_session)
    wallet = credits.ensure_wallet(db_session, user)
    wallet.balance = 8  # nearly all used on Free
    db_session.commit()
    user.plan = PlanTier.max
    db_session.commit()
    wallet = credits.ensure_wallet(db_session, user)
    extra = monthly_credits_for(PlanTier.max) - monthly_credits_for(PlanTier.free)
    assert wallet.monthly_grant == monthly_credits_for(PlanTier.max) and wallet.balance == 8 + extra
    assert db_session.query(CreditTransaction).filter_by(user_id=user.id, kind="plan_upgrade").count() == 1
    credits.ensure_wallet(db_session, user)  # no second top-up
    assert db_session.query(CreditTransaction).filter_by(user_id=user.id, kind="plan_upgrade").count() == 1


def test_credits_refill_when_the_month_ends(db_session):
    user = _user(db_session, PlanTier.pro)
    wallet = credits.ensure_wallet(db_session, user)
    wallet.balance = 0
    wallet.period_end = credits.utcnow() - timedelta(days=65)  # missed two refills
    db_session.commit()
    wallet = credits.ensure_wallet(db_session, user)
    assert wallet.balance == monthly_credits_for(PlanTier.pro)
    assert credits._utc(wallet.period_end) > credits.utcnow() > credits._utc(wallet.period_start)


def test_running_out_says_what_to_do(db_session):
    user = _user(db_session, PlanTier.pro)
    wallet = credits.ensure_wallet(db_session, user)
    wallet.balance = 0
    db_session.commit()
    try:
        credits.debit_usage(db_session, user, model_id="anthropic:claude-sonnet-4-5", tokens_in=1000, tokens_out=1000,
                            idempotency_key="t1")
    except PermissionError as exc:
        assert "refill on" in str(exc) and "own model key" in str(exc)
    else:
        raise AssertionError("should have stopped")
