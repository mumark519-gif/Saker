"""Payment provider abstraction — Stripe Checkout + webhooks when configured."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import BillingEvent, PlanTier, Subscription, User
from app.services.credits import sync_plan_grant

logger = logging.getLogger(__name__)


class PaymentProvider(ABC):
    name: str

    @abstractmethod
    def create_checkout(self, db: Session, user: User, plan: str) -> dict[str, Any]:
        ...

    @abstractmethod
    def handle_webhook(self, db: Session, payload: bytes, signature: str | None) -> dict[str, Any]:
        ...


class NoneProvider(PaymentProvider):
    name = "none"

    def create_checkout(self, db: Session, user: User, plan: str) -> dict[str, Any]:
        raise RuntimeError("Billing provider not configured")

    def handle_webhook(self, db: Session, payload: bytes, signature: str | None) -> dict[str, Any]:
        raise RuntimeError("Billing provider not configured")


class StripeProvider(PaymentProvider):
    name = "stripe"

    def create_checkout(self, db: Session, user: User, plan: str) -> dict[str, Any]:
        settings = get_settings()
        if not settings.stripe_secret_key:
            raise RuntimeError("STRIPE_SECRET_KEY not configured")
        price_map = {
            "key": settings.stripe_price_key,
            "pro": settings.stripe_price_pro,
            "max": settings.stripe_price_max,
            "team": settings.stripe_price_team,
        }
        price = price_map.get(plan.lower(), "")
        if not price:
            raise RuntimeError(f"No Stripe price ID configured for plan={plan}")
        import stripe

        stripe.api_key = settings.stripe_secret_key
        session = stripe.checkout.Session.create(
            mode="subscription",
            line_items=[{"price": price, "quantity": 1}],
            success_url=f"{settings.app_base_url}/app/settings/plans?checkout=success",
            cancel_url=f"{settings.app_base_url}/app/settings/plans?checkout=cancel",
            client_reference_id=str(user.id),
            metadata={"user_id": str(user.id), "plan": plan.lower()},
            customer_email=user.email,
        )
        db.add(
            BillingEvent(
                user_id=user.id,
                kind="checkout_session",
                amount_cents=0,
                provider="stripe",
                provider_ref=session.id,
                meta={"plan": plan, "url": session.url},
            )
        )
        db.commit()
        return {"provider": "stripe", "checkout_url": session.url, "session_id": session.id}

    def handle_webhook(self, db: Session, payload: bytes, signature: str | None) -> dict[str, Any]:
        settings = get_settings()
        if not settings.stripe_webhook_secret:
            raise RuntimeError("STRIPE_WEBHOOK_SECRET not configured")
        import stripe

        stripe.api_key = settings.stripe_secret_key
        event = stripe.Webhook.construct_event(payload, signature or "", settings.stripe_webhook_secret)
        etype = event["type"]
        data = event["data"]["object"]
        if etype == "checkout.session.completed":
            user_id = (data.get("metadata") or {}).get("user_id") or data.get("client_reference_id")
            plan = (data.get("metadata") or {}).get("plan") or "pro"
            if user_id:
                user = db.get(User, __import__("uuid").UUID(user_id))
                if user:
                    _apply_plan(
                        db,
                        user,
                        plan,
                        provider_subscription_id=data.get("subscription") or data.get("id"),
                        provider_customer_id=data.get("customer"),
                    )
                    db.add(
                        BillingEvent(
                            user_id=user.id,
                            kind="checkout_completed",
                            amount_cents=int(data.get("amount_total") or 0),
                            provider="stripe",
                            provider_ref=data.get("id"),
                            meta={"plan": plan},
                        )
                    )
                    db.commit()
        elif etype in {"customer.subscription.deleted", "invoice.payment_failed"}:
            logger.info("stripe webhook %s ref=%s", etype, data.get("id"))
            subscription_id = data.get("id") or data.get("subscription")
            sub = db.query(Subscription).filter(Subscription.provider_subscription_id == subscription_id).first()
            if sub:
                if etype == "customer.subscription.deleted":
                    sub.status = "cancelled"
                    sub.current_period_end = None
                    user = db.get(User, sub.user_id)
                    if user:
                        user.plan = PlanTier.free
                        sync_plan_grant(db, user)
                    db.add(BillingEvent(
                        user_id=sub.user_id,
                        kind="subscription_cancelled",
                        provider="stripe",
                        provider_ref=subscription_id,
                        meta={"status": "cancelled"},
                    ))
                else:
                    sub.status = "past_due"
                    db.add(BillingEvent(
                        user_id=sub.user_id,
                        kind="payment_failed",
                        provider="stripe",
                        provider_ref=subscription_id,
                        meta={"status": "past_due"},
                    ))
                db.commit()
        elif etype == "customer.subscription.updated":
            subscription_id = data.get("id")
            sub = db.query(Subscription).filter(Subscription.provider_subscription_id == subscription_id).first()
            if sub:
                sub.status = str(data.get("status") or sub.status)
                period_end = data.get("current_period_end")
                if period_end:
                    sub.current_period_end = datetime.fromtimestamp(int(period_end), tz=timezone.utc)
                metadata = data.get("metadata") or {}
                plan = metadata.get("plan")
                if plan:
                    try:
                        sub.plan = PlanTier(plan.lower())
                        user = db.get(User, sub.user_id)
                        if user:
                            user.plan = sub.plan
                            sync_plan_grant(db, user)
                    except ValueError:
                        pass
                db.add(BillingEvent(
                    user_id=sub.user_id,
                    kind="subscription_updated",
                    provider="stripe",
                    provider_ref=subscription_id,
                    meta={"status": sub.status},
                ))
                db.commit()
        elif etype in {"invoice.paid", "invoice.payment_succeeded", "charge.refunded"}:
            subscription_id = data.get("subscription")
            sub = db.query(Subscription).filter(Subscription.provider_subscription_id == subscription_id).first() if subscription_id else None
            if sub:
                sub.status = "active"
                db.add(BillingEvent(
                    user_id=sub.user_id,
                    kind="refund" if etype == "charge.refunded" else "invoice_paid",
                    amount_cents=int(data.get("amount_refunded") or data.get("amount_paid") or 0),
                    provider="stripe",
                    provider_ref=data.get("id"),
                    meta={"type": etype},
                ))
                db.commit()
        return {"ok": True, "type": etype}


def _apply_plan(
    db: Session,
    user: User,
    plan: str,
    *,
    provider_subscription_id: str | None,
    provider_customer_id: str | None = None,
) -> None:
    try:
        user.plan = PlanTier(plan.lower())
    except ValueError:
        user.plan = PlanTier.pro
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub:
        sub = Subscription(user_id=user.id, provider="stripe", status="active", plan=user.plan)
        db.add(sub)
    sub.provider = "stripe"
    if provider_customer_id:
        sub.provider_customer_id = provider_customer_id
    sub.status = "active"
    sub.plan = user.plan
    sub.provider_subscription_id = provider_subscription_id
    sub.current_period_end = datetime.now(timezone.utc) + timedelta(days=30)
    sync_plan_grant(db, user)
    db.commit()


def get_payment_provider() -> PaymentProvider:
    settings = get_settings()
    if settings.billing_provider == "stripe":
        return StripeProvider()
    return NoneProvider()
