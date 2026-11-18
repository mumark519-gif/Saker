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
            "pro": settings.stripe_price_pro,
            "max": settings.stripe_price_max,
            "ultra": getattr(settings, "stripe_price_ultra", "") or "",
        }
        price = price_map.get(plan.lower(), "")
        if not price:
            raise RuntimeError(f"No Stripe price ID configured for plan={plan}")
        import stripe

        stripe.api_key = settings.stripe_secret_key
        session = stripe.checkout.Session.create(
            mode="subscription",
            line_items=[{"price": price, "quantity": 1}],
            success_url=f"{settings.app_base_url}/app/settings?checkout=success",
            cancel_url=f"{settings.app_base_url}/app/settings?checkout=cancel",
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
                    _apply_plan(db, user, plan, provider_subscription_id=data.get("subscription") or data.get("id"))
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
            # Soft-fail: without user mapping we still acknowledge the event.
        return {"ok": True, "type": etype}


def _apply_plan(db: Session, user: User, plan: str, *, provider_subscription_id: str | None) -> None:
    try:
        user.plan = PlanTier(plan.lower())
    except ValueError:
        user.plan = PlanTier.pro
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub:
        sub = Subscription(user_id=user.id, provider="stripe", status="active", plan=user.plan)
        db.add(sub)
    sub.provider = "stripe"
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
