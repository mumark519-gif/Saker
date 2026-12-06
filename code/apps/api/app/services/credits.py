from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import CreditTransaction, CreditWallet, PlanTier, User
from app.services.plans import estimate_credits, monthly_credits_for


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_wallet(db: Session, user: User) -> CreditWallet:
    wallet = db.query(CreditWallet).filter(CreditWallet.user_id == user.id).first()
    if wallet:
        return wallet
    grant = monthly_credits_for(user.plan)
    now = utcnow()
    wallet = CreditWallet(
        user_id=user.id,
        balance=grant,
        monthly_grant=grant,
        period_start=now,
        period_end=now + timedelta(days=30),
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
        raise PermissionError("Insufficient credits")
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


def sync_plan_grant(db: Session, user: User) -> CreditWallet:
    wallet = ensure_wallet(db, user)
    wallet.monthly_grant = monthly_credits_for(user.plan)
    db.commit()
    db.refresh(wallet)
    return wallet
