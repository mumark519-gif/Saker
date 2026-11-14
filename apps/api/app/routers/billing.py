from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import BillingEvent, PlanTier, Subscription, UsageEvent, User
from app.schemas import CheckoutRequest, UsageSummary
from app.services.credits import list_transactions, sync_plan_grant, wallet_summary
from app.services.entitlements import limits_for
from app.services.plans import list_plans, pricing_payload

router = APIRouter(prefix="/api/billing", tags=["billing"])


@router.get("/plans")
def plans(audience: str | None = None) -> dict:
    """Public plan catalog — prices come from backend configuration only."""
    payload = pricing_payload()
    if audience:
        payload["plans"] = list_plans(audience)
    payload["billing_configured"] = get_settings().billing_provider not in {"", "none"}
    return payload


@router.get("/credits")
def credits(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return wallet_summary(db, user)


@router.get("/credits/transactions")
def credit_transactions(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return {"transactions": list_transactions(db, user)}


@router.get("/usage", response_model=UsageSummary)
def usage(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> UsageSummary:
    row = (
        db.query(
            func.coalesce(func.sum(UsageEvent.tokens_in), 0),
            func.coalesce(func.sum(UsageEvent.tokens_out), 0),
            func.coalesce(func.sum(UsageEvent.cost_micros), 0),
        )
        .filter(UsageEvent.user_id == user.id)
        .one()
    )
    return UsageSummary(
        plan=user.plan,
        tokens_in=int(row[0]),
        tokens_out=int(row[1]),
        cost_micros=int(row[2]),
        limits=limits_for(user),
    )


@router.get("/subscription")
def subscription(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    return {
        "plan": user.plan.value,
        "provider": sub.provider if sub else "none",
        "status": sub.status if sub else "active",
        "current_period_end": sub.current_period_end.isoformat() if sub and sub.current_period_end else None,
        "limits": limits_for(user),
    }


@router.get("/history")
def history(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    events = (
        db.query(BillingEvent)
        .filter(BillingEvent.user_id == user.id)
        .order_by(BillingEvent.created_at.desc())
        .limit(50)
        .all()
    )
    return {
        "events": [
            {
                "id": str(e.id),
                "kind": e.kind,
                "amount_cents": e.amount_cents,
                "currency": e.currency,
                "provider": e.provider,
                "provider_ref": e.provider_ref,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ]
    }


@router.post("/checkout")
def checkout(body: CheckoutRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    settings = get_settings()
    if settings.billing_provider in {"", "none"}:
        raise HTTPException(
            status_code=503,
            detail="Billing provider not configured. Set BILLING_PROVIDER and provider credentials.",
        )
    if settings.billing_provider == "stripe":
        if not settings.stripe_secret_key:
            raise HTTPException(status_code=503, detail="Stripe secret key not configured")
        # Honest stub: do not simulate successful payment in production.
        if settings.is_production:
            raise HTTPException(
                status_code=501,
                detail="Stripe Checkout session creation requires live Stripe price IDs and is not fully wired yet",
            )
        db.add(
            BillingEvent(
                user_id=user.id,
                kind="checkout_attempt",
                amount_cents=0,
                provider="stripe",
                meta={"plan": body.plan, "env": settings.app_env},
            )
        )
        db.commit()
        return {
            "status": "blocked",
            "message": "Stripe adapter present but Checkout session not created without verified price configuration",
            "plan": body.plan,
        }
    raise HTTPException(status_code=503, detail=f"Unsupported billing provider: {settings.billing_provider}")


@router.post("/dev/set-plan")
def dev_set_plan(plan: PlanTier, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Development-only plan switcher. Disabled in production."""
    if get_settings().is_production:
        raise HTTPException(status_code=403, detail="Not available in production")
    user.plan = plan
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if sub:
        sub.plan = plan
    else:
        db.add(Subscription(user_id=user.id, plan=plan, provider="none", status="active"))
    db.add(BillingEvent(user_id=user.id, kind="dev_plan_set", provider="none", meta={"plan": plan.value}))
    sync_plan_grant(db, user)
    db.commit()
    return {"plan": plan.value, "credits": wallet_summary(db, user)}
