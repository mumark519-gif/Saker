from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import BillingEvent, PlanTier, Subscription, UsageEvent, User
from app.schemas import CheckoutRequest, UsageSummary
from app.services import payments
from app.services.credits import list_transactions, sync_plan_grant, wallet_summary
from app.services.entitlements import limits_for
from app.services.plans import list_plans, pricing_payload

router = APIRouter(prefix="/api/billing", tags=["billing"])


@router.get("/plans")
def plans(audience: str | None = None) -> dict:
    payload = pricing_payload()
    if audience:
        payload["plans"] = list_plans(audience)
    payload["billing_configured"] = payments.configured()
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
        "paddle": payments.live_subscription(db, user),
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
                "label": _history_label(e),
                "plan": (e.meta or {}).get("plan"),
                "receipt": bool((e.meta or {}).get("transaction_id")) and e.kind == "transaction.completed",
                "transaction_id": (e.meta or {}).get("transaction_id") if e.kind == "transaction.completed" else None,
                "amount_cents": e.amount_cents,
                "currency": e.currency,
                "provider": e.provider,
                "provider_ref": e.provider_ref,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
            if e.kind not in _QUIET_EVENTS
        ]
    }


# Paddle sends several events per payment; the history shows the ones a person cares about.
_QUIET_EVENTS = {"transaction.created", "transaction.ready", "transaction.updated", "transaction.billed",
                 "transaction.paid", "subscription.created", "subscription.activated", "subscription.trialing",
                 "subscription.imported", "checkout_started"}


def _history_label(e: BillingEvent) -> str:
    plan = str((e.meta or {}).get("plan") or "").title()
    return {
        "transaction.completed": f"Payment for {plan}" if plan else "Payment",
        "transaction.payment_failed": "Payment didn't go through",
        "subscription.updated": "Plan updated",
        "subscription.canceled": "Plan ended",
        "subscription.paused": "Plan paused",
        "subscription.resumed": "Plan resumed",
        "subscription.past_due": "Payment overdue",
        "dev_plan_set": "Plan set by support",
    }.get(e.kind, e.kind.replace("_", " ").replace(".", " ").capitalize())


def _billing_error(exc: payments.BillingError) -> HTTPException:
    return HTTPException(status_code=400 if payments.configured() else 503, detail=str(exc))


@router.post("/subscription/cancel")
def cancel_subscription(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Cancel at the end of the paid period. The plan drops to Free when Paddle says it ended."""
    try:
        return payments.cancel(db, user)
    except payments.BillingError as exc:
        raise _billing_error(exc) from exc


class ChangeSubscriptionRequest(BaseModel):
    plan: Literal["pro", "max", "ultra", "team"]
    interval: Literal["month", "year"] = "month"


@router.post("/subscription/change")
def change_subscription(
    body: ChangeSubscriptionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    try:
        return payments.change_plan(db, user, body.plan, body.interval)
    except payments.BillingError as exc:
        raise _billing_error(exc) from exc


@router.post("/subscription/change/preview")
def preview_subscription_change(
    body: ChangeSubscriptionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """What switching plans costs today, before the person confirms."""
    try:
        return payments.preview_change(db, user, body.plan, body.interval)
    except payments.BillingError as exc:
        raise _billing_error(exc) from exc


@router.post("/subscription/resume")
def resume_subscription(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Keep a plan that was set to cancel at the end of the period."""
    try:
        return payments.resume(db, user)
    except payments.BillingError as exc:
        raise _billing_error(exc) from exc


@router.get("/receipts/{transaction_id}")
def receipt(transaction_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """A short-lived link to the PDF invoice for one payment."""
    try:
        return {"url": payments.receipt_url(db, user, transaction_id)}
    except payments.BillingError as exc:
        raise _billing_error(exc) from exc


@router.post("/checkout")
def checkout(body: CheckoutRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    if not payments.configured():
        raise HTTPException(status_code=503, detail="Checkout isn't available yet. Contact support to upgrade.")
    try:
        return payments.create_checkout(db, user, body.plan, body.interval)
    except payments.BillingError as exc:
        raise _billing_error(exc) from exc


class ExtraUsageRequest(BaseModel):
    usd: int


@router.post("/extra-usage")
def extra_usage(body: ExtraUsageRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Buy extra usage, like Claude's: spent only after you reach a 5-hour or weekly limit."""
    if not payments.configured():
        raise HTTPException(status_code=503, detail="Payments aren't set up yet.")
    try:
        return payments.buy_extra_usage(db, user, body.usd)
    except payments.BillingError as exc:
        raise _billing_error(exc) from exc


@router.get("/paddle-config")
def paddle_config() -> dict:
    """Public settings for Paddle.js on the /checkout page (the client token is meant to be public)."""
    s = get_settings()
    return {"environment": s.paddle_environment, "client_token": s.paddle_client_token if payments.configured() else ""}


@router.post("/portal")
def billing_portal(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Paddle customer portal: change card, download invoices, cancel."""
    if not payments.configured():
        raise HTTPException(status_code=503, detail="Billing isn't set up yet.")
    try:
        return {"url": payments.portal_url(db, user)}
    except payments.BillingError as exc:
        raise _billing_error(exc) from exc


@router.post("/webhook")
async def webhook(
    request: Request,
    db: Session = Depends(get_db),
    paddle_signature: str | None = Header(default=None, alias="Paddle-Signature"),
) -> dict:
    """Paddle webhooks. Verifies the signature; never trusts the browser about plans."""
    if not payments.configured():
        raise HTTPException(status_code=503, detail="Billing provider not configured")
    payload = await request.body()
    try:
        return payments.handle_webhook(db, payload, paddle_signature)
    except payments.BillingError as exc:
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
