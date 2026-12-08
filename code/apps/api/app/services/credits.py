from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import CreditTransaction, CreditWallet, PlanTier, User
from app.services.plans import estimate_credits


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


PERIOD = timedelta(days=30)


def _utc(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def _refresh(db: Session, user: User, wallet: CreditWallet) -> bool:
    """Wallets from the monthly-credit plans switch once to usage limits: the old monthly allowance is replaced
    by 5-hour and weekly limits (services/usage_limits.py), and the balance now holds only extra credits."""
    if wallet.monthly_grant:
        db.add(CreditTransaction(user_id=user.id, kind="usage_limits_start", amount=-wallet.balance, balance_after=0,
                                 idempotency_key=f"limits:{user.id}", meta={"plan": user.plan.value,
                                                                            "old_balance": wallet.balance}))
        wallet.balance = 0
        wallet.monthly_grant = 0
        return True
    return False


def ensure_wallet(db: Session, user: User) -> CreditWallet:
    """Every account has a wallet. Its period_start anchors the weekly limit; its balance is extra credits."""
    wallet = db.query(CreditWallet).filter(CreditWallet.user_id == user.id).first()
    if wallet:
        if _refresh(db, user, wallet):
            db.commit()
            db.refresh(wallet)
        return wallet
    now = utcnow()
    wallet = CreditWallet(user_id=user.id, balance=0, monthly_grant=0, period_start=now, period_end=None)
    db.add(wallet)
    db.commit()
    db.refresh(wallet)
    return wallet


def wallet_summary(db: Session, user: User) -> dict:
    from app.services.usage_limits import status

    usage = status(db, user)
    return {**usage, "balance": usage["extra_credits"]}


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
) -> CreditTransaction:
    """Count one model answer toward the person's 5-hour and weekly limits (none if it ran on their own key)."""
    from app.services import usage_limits
    from app.services.provider_keys import has_own_key

    from app.services.plans import needs_extra_usage

    own_key = has_own_key(db, user.id, model_id.split(":", 1)[0])
    return usage_limits.record(
        db, user, 0 if own_key else estimate_credits(model_id, tokens_in, tokens_out), kind="usage",
        idempotency_key=idempotency_key, own_key=own_key, extra_only=needs_extra_usage(model_id, _plan_of(user)),
        meta={"model_id": model_id, "tokens_in": tokens_in, "tokens_out": tokens_out, **(meta or {})})


def _plan_of(user: User) -> str:
    plan = getattr(user, "plan", None)
    return str(getattr(plan, "value", plan) or "free")


def require_usage(db: Session, user: User, model_id: str | None = None) -> None:
    """Before starting new work: raises PermissionError with a plain message when a limit is reached.
    Models that run on extra usage only need some extra usage, and don't depend on the plan's limits."""
    from app.services.plans import needs_extra_usage
    from app.services.provider_keys import has_own_key
    from app.services.usage_limits import check

    if needs_extra_usage(model_id, _plan_of(user)) and not has_own_key(db, user.id, model_id.split(":", 1)[0]):
        if int(ensure_wallet(db, user).balance or 0) <= 0:
            raise PermissionError("On your plan this model runs on extra usage. Add extra usage in Settings, "
                                  "switch to Max or Ultra, or pick another model.")
        return
    check(db, user)


def sync_plan_grant(db: Session, user: User) -> CreditWallet:
    """After a plan change. Limits follow the plan directly, so this only makes sure the wallet exists."""
    return ensure_wallet(db, user)
