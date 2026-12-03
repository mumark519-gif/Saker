from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from typing import Literal
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import BillingEvent, PlanTier, Subscription, UsageEvent, User
from app.schemas import CheckoutRequest, UsageSummary
from app.services.credits import list_transactions, sync_plan_grant, wallet_summary
from app.services.entitlements import limits_for
from app.services.payments import get_payment_provider
from app.services.plans import list_plans, pricing_payload

router = APIRouter(prefix="/api/billing", tags=["billing"])


@router.get("/plans")
def plans(audience: str | None = None) -> dict:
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


@router.post("/subscription/cancel")
def cancel_subscription(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    settings = get_settings()
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub or not sub.provider_subscription_id or settings.billing_provider != "stripe":
        raise HTTPException(status_code=400, detail="No active Stripe subscription")
    import stripe

    stripe.api_key = settings.stripe_secret_key
    try:
        stripe.Subscription.cancel(sub.provider_subscription_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    sub.status = "cancelled"
    sub.current_period_end = None
    user.plan = PlanTier.free
    sync_plan_grant(db, user)
    db.commit()
    return {"ok": True, "status": "cancelled"}


class ChangeSubscriptionRequest(BaseModel):
    plan: Literal["key", "pro", "max"]


@router.post("/subscription/change")
def change_subscription(
    body: ChangeSubscriptionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    settings = get_settings()
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub or not sub.provider_subscription_id or settings.billing_provider != "stripe":
        raise HTTPException(status_code=400, detail="No active Stripe subscription")
    price_map = {
        "key": settings.stripe_price_key,
        "pro": settings.stripe_price_pro,
        "max": settings.stripe_price_max,
    }
    price = price_map.get(body.plan)
    if not price:
        raise HTTPException(status_code=503, detail="Stripe price ID not configured")
    import stripe

    stripe.api_key = settings.stripe_secret_key
    try:
        subscription = stripe.Subscription.retrieve(sub.provider_subscription_id)
        item_id = subscription["items"]["data"][0]["id"]
        stripe.Subscription.modify(
            sub.provider_subscription_id,
            items=[{"id": item_id, "price": price}],
            proration_behavior="create_prorations",
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    user.plan = PlanTier(body.plan)
    sub.plan = user.plan
    sync_plan_grant(db, user)
    db.commit()
    return {"ok": True, "plan": body.plan}


@router.post("/checkout")
def checkout(body: CheckoutRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    settings = get_settings()
    if settings.billing_provider in {"", "none"}:
        raise HTTPException(
            status_code=503,
            detail="Checkout isn't available yet. Contact support to upgrade.",
        )
    provider = get_payment_provider()
    try:
        return provider.create_checkout(db, user, body.plan)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/portal")
def billing_portal(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Stripe customer portal: change card, download invoices, cancel or switch plan."""
    settings = get_settings()
    if settings.billing_provider != "stripe" or not settings.stripe_secret_key:
        raise HTTPException(status_code=503, detail="Billing isn't set up yet.")
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub or not sub.provider_customer_id:
        raise HTTPException(status_code=404, detail="You don't have a paid plan to manage yet.")
    import stripe

    stripe.api_key = settings.stripe_secret_key
    try:
        session = stripe.billing_portal.Session.create(
            customer=sub.provider_customer_id,
            return_url=f"{settings.app_base_url}/app/settings/plans",
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail="Couldn't open the billing portal. Try again.") from exc
    return {"url": session.url}


@router.post("/webhook")
async def webhook(
    request: Request,
    db: Session = Depends(get_db),
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
) -> dict:
    """Stripe (or other provider) webhook — verifies signature; never trusts client claims."""
    settings = get_settings()
    if settings.billing_provider in {"", "none"}:
        raise HTTPException(status_code=503, detail="Billing provider not configured")
    payload = await request.body()
    provider = get_payment_provider()
    try:
        return provider.handle_webhook(db, payload, stripe_signature)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/dev/set-plan")
def dev_set_plan(plan: PlanTier, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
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
