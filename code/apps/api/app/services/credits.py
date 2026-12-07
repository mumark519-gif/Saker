from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import CreditTransaction, CreditWallet, PlanTier, User
from app.services.plans import estimate_credits, monthly_credits_for


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


PERIOD = timedelta(days=30)


def _utc(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def _refresh(db: Session, user: User, wallet: CreditWallet) -> bool:
    """Keep the wallet in step with time and plan: each new period refills it to the plan's grant (unused credits
    don't carry over), and moving to a bigger plan adds the difference right away. Returns True if it changed."""
    now = utcnow()
    grant = monthly_credits_for(user.plan)
    end = _utc(wallet.period_end)
    if end is None or end <= now:
        start = now if end is None else end + PERIOD * ((now - end) // PERIOD)
        wallet.period_start, wallet.period_end = start, start + PERIOD
        wallet.balance = grant
        wallet.monthly_grant = grant
        db.add(CreditTransaction(user_id=user.id, kind="monthly_grant", amount=grant, balance_after=grant,
                                 idempotency_key=f"refill:{user.id}:{start.isoformat()}", meta={"plan": user.plan.value}))
        return True
    if grant > wallet.monthly_grant:
        extra = grant - wallet.monthly_grant
        wallet.balance += extra
        wallet.monthly_grant = grant
        db.add(CreditTransaction(user_id=user.id, kind="plan_upgrade", amount=extra, balance_after=wallet.balance,
                                 idempotency_key=f"upgrade:{user.id}:{user.plan.value}:{now.isoformat()}",
                                 meta={"plan": user.plan.value}))
        return True
    if grant < wallet.monthly_grant:
        wallet.monthly_grant = grant  # a smaller plan applies from the next refill; credits already given stay
        return True
    return False


def ensure_wallet(db: Session, user: User) -> CreditWallet:
    wallet = db.query(CreditWallet).filter(CreditWallet.user_id == user.id).first()
    if wallet:
        if _refresh(db, user, wallet):
            db.commit()
            db.refresh(wallet)
        return wallet
    grant = monthly_credits_for(user.plan)
    now = utcnow()
    wallet = CreditWallet(
        user_id=user.id,
        balance=grant,
        monthly_grant=grant,
        period_start=now,
        period_end=now + PERIOD,
    )
    db.add(wallet)
    db.flush()
    db.add(
        CreditTransaction(
            user_id=user.id,
            kind="monthly_grant",
            amount=grant,
            balance_after=grant,
            idempotency_key=f"grant:{user.id}:{now.strftime('%Y%m')}",
            meta={"plan": user.plan.value},
        )
    )
    db.commit()
    db.refresh(wallet)
    return wallet


def wallet_summary(db: Session, user: User) -> dict:
    wallet = ensure_wallet(db, user)
    return {
        "balance": wallet.balance,
        "monthly_grant": wallet.monthly_grant,
        "period_start": wallet.period_start.isoformat() if wallet.period_start else None,
        "period_end": wallet.period_end.isoformat() if wallet.period_end else None,
        "plan": user.plan.value,
    }


def list_transactions(db: Session, user: User, limit: int = 50) -> list[dict]:
    rows = (
        db.query(CreditTransaction)
        .filter(CreditTransaction.user_id == user.id)
        .order_by(CreditTransaction.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": str(r.id),
            "kind": r.kind,
            "amount": r.amount,
            "balance_after": r.balance_after,
            "meta": r.meta,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


def debit_usage(
    db: Session,
    user: User,
    *,
    model_id: str,
    tokens_in: int,
    tokens_out: int,
    idempotency_key: str,
    meta: dict | None = None,
) -> CreditWallet:
    existing = (
        db.query(CreditTransaction)
        .filter(CreditTransaction.idempotency_key == idempotency_key)
        .first()
    )
    if existing:
        return ensure_wallet(db, user)

    from app.services.plans import trial_active

    if user.plan == PlanTier.free and not trial_active(user):
        raise PermissionError("Your Saker trial has ended. Choose a plan to keep going.")
    wallet = ensure_wallet(db, user)
    from app.services.provider_keys import has_own_key

    own_key = has_own_key(db, user.id, model_id.split(":", 1)[0])
    # Requests on the user's own provider key cost them nothing in Saker credits.
    amount = 0 if own_key else -estimate_credits(model_id, tokens_in, tokens_out)
    if own_key:
        meta = {**(meta or {}), "own_key": True}
    if wallet.balance + amount < 0:
        raise PermissionError(out_of_credits_message(wallet))
    wallet.balance += amount
    db.add(
        CreditTransaction(
            user_id=user.id,
            kind="usage",
            amount=amount,
            balance_after=wallet.balance,
            idempotency_key=idempotency_key,
            meta={"model_id": model_id, "tokens_in": tokens_in, "tokens_out": tokens_out, **(meta or {})},
        )
    )
    db.commit()
    db.refresh(wallet)
    return wallet


def out_of_credits_message(wallet: CreditWallet | None = None) -> str:
    """What the person reads when credits run out: what happened and what they can do."""
    end = _utc(wallet.period_end) if wallet is not None else None
    when = f" on {end:%B} {end.day}" if end else ""
    return (f"You've used this month's Saker Code credits. They refill{when}. To keep going now, upgrade your plan "
            "or add your own model key in Settings.")


def sync_plan_grant(db: Session, user: User) -> CreditWallet:
    """After a plan change: ensure_wallet tops the wallet up to the new plan."""
    return ensure_wallet(db, user)
