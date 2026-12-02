from __future__ import annotations

import json
import os
from collections.abc import Iterator, Mapping
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.core.settings import settings
from app.database import get_db
from app.enterprise.billing.service import ACTIVE_SUBSCRIPTION_STATUSES
from app.enterprise.billing.stripe_adapter import StripeAdapter
from app.enterprise.commercial import PLANS, ensure_personal_organization
from app.models import Organization, Subscription, WebhookEvent

router = APIRouter(prefix="/billing", tags=["billing"])

PRICE_ENV_BY_PLAN = {
    "pro": "STRIPE_PRO_PRICE_ID",
    "max": "STRIPE_MAX_PRICE_ID",
    "business": "STRIPE_BUSINESS_PRICE_ID",
    "enterprise": "STRIPE_ENTERPRISE_PRICE_ID",
}
SUPPORTED_WEBHOOK_EVENTS = {
    "checkout.session.completed",
    "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed",
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "invoice.paid",
    "invoice.payment_succeeded",
    "invoice.payment_failed",
}


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _walk(value: Any) -> Iterator[Mapping[str, Any]]:
    """Yield mappings nested in a Stripe object.

    Stripe has changed the invoice nesting used for subscription metadata over
    time. Walking the signed object lets Saker support both the legacy
    ``subscription_details`` shape and the newer ``parent`` shape without
    depending on a particular Stripe SDK version.
    """

    if isinstance(value, Mapping):
        yield value
        for nested in value.values():
            yield from _walk(nested)
    elif isinstance(value, (list, tuple)):
        for nested in value:
            yield from _walk(nested)


def _identifier(value: Any) -> str | None:
    if isinstance(value, Mapping):
        value = value.get("id")
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _metadata_value(obj: Mapping[str, Any], key: str) -> str | None:
    for node in _walk(obj):
        metadata = _mapping(node.get("metadata"))
        value = metadata.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _normalized_plan(value: Any) -> str | None:
    if value is None:
        return None
    plan = str(value).strip().lower()
    return plan if plan in PLANS else None


def _configured_price_plans() -> dict[str, str]:
    return {
        price_id: plan
        for plan, env_name in PRICE_ENV_BY_PLAN.items()
        if (price_id := os.getenv(env_name))
    }


def _plan_from_prices(obj: Mapping[str, Any]) -> str | None:
    price_plans = _configured_price_plans()
    if not price_plans:
        return None

    for node in _walk(obj):
        for key in ("price", "price_id", "plan"):
            price_id = _identifier(node.get(key))
            if price_id and price_id in price_plans:
                return price_plans[price_id]
    return None


def _subscription_id(event_type: str, obj: Mapping[str, Any]) -> str | None:
    if event_type.startswith("customer.subscription."):
        return _identifier(obj.get("id"))

    direct = _identifier(obj.get("subscription"))
    if direct:
        return direct

    for node in _walk(obj):
        subscription_id = _identifier(node.get("subscription"))
        if subscription_id:
            return subscription_id
    return None


def _customer_id(obj: Mapping[str, Any]) -> str | None:
    direct = _identifier(obj.get("customer"))
    if direct:
        return direct
    for node in _walk(obj):
        customer_id = _identifier(node.get("customer"))
        if customer_id:
            return customer_id
    return None


def _event_status(event_type: str, obj: Mapping[str, Any]) -> str | None:
    if event_type == "customer.subscription.deleted":
        return "cancelled"
    if event_type in {
        "checkout.session.async_payment_failed",
        "invoice.payment_failed",
    }:
        return "past_due"
    if event_type in {"invoice.paid", "invoice.payment_succeeded"}:
        return "active"
    if event_type.startswith("customer.subscription."):
        return str(obj.get("status") or "active").strip().lower()
    if event_type.startswith("checkout.session."):
        payment_status = str(obj.get("payment_status") or "paid").strip().lower()
        return "incomplete" if payment_status == "unpaid" else "active"
    return None


def _find_subscription(
    db: Session,
    *,
    provider_subscription_id: str | None,
    provider_customer_id: str | None,
    organization_id: str | None,
) -> Subscription | None:
    if provider_subscription_id:
        subscription = (
            db.query(Subscription)
            .filter(Subscription.provider_subscription_id == provider_subscription_id)
            .order_by(Subscription.id.desc())
            .first()
        )
        if subscription:
            return subscription

    if provider_customer_id:
        subscription = (
            db.query(Subscription)
            .filter(Subscription.provider_customer_id == provider_customer_id)
            .order_by(Subscription.id.desc())
            .first()
        )
        if subscription:
            return subscription

    if organization_id:
        return (
            db.query(Subscription)
            .filter(Subscription.organization_id == organization_id)
            .order_by(Subscription.id.desc())
            .first()
        )
    return None


def apply_stripe_event(db: Session, event: Mapping[str, Any]) -> bool:
    """Apply one verified Stripe event to Saker's local entitlements.

    The organization plan is the authorization source used by usage limits, so
    it and the latest subscription plan must change atomically. Unknown plans
    fail closed to the free entitlement rather than granting paid capacity.
    """

    event_type = str(event.get("type") or "")
    if event_type not in SUPPORTED_WEBHOOK_EVENTS:
        return False

    obj = _mapping(_mapping(event.get("data")).get("object"))
    provider_subscription_id = _subscription_id(event_type, obj)
    provider_customer_id = _customer_id(obj)
    metadata_organization_id = (
        _metadata_value(obj, "organization_id")
        or _identifier(obj.get("client_reference_id"))
    )

    subscription = _find_subscription(
        db,
        provider_subscription_id=provider_subscription_id,
        provider_customer_id=provider_customer_id,
        organization_id=metadata_organization_id,
    )

    # A provider identity already linked locally is stronger than mutable event
    # metadata and prevents accidentally applying an event to another workspace.
    organization_id = (
        subscription.organization_id if subscription else metadata_organization_id
    )
    if not organization_id:
        return False

    organization = (
        db.query(Organization).filter(Organization.id == organization_id).first()
    )
    if not organization:
        return False

    if not subscription:
        subscription = Subscription(organization_id=organization.id)

    status = _event_status(event_type, obj)
    if not status:
        return False

    # A late invoice success for an already deleted subscription must not
    # resurrect it. A genuinely new subscription has a new provider ID and is
    # still accepted through checkout/subscription-created events.
    if (
        event_type in {"invoice.paid", "invoice.payment_succeeded"}
        and subscription.status in {"cancelled", "canceled"}
        and (
            not provider_subscription_id
            or provider_subscription_id == subscription.provider_subscription_id
        )
    ):
        return False

    plan = (
        _normalized_plan(_metadata_value(obj, "plan"))
        or _plan_from_prices(obj)
    )
    if status in ACTIVE_SUBSCRIPTION_STATUSES:
        # Existing paid linkage is a valid fallback for renewal events that do
        # not repeat metadata or expanded line items.
        if not plan and subscription.plan in PLANS and subscription.plan != "free":
            plan = subscription.plan
        if not plan and organization.plan in PLANS and organization.plan != "free":
            plan = organization.plan
        entitlement_plan = plan or "free"
    else:
        entitlement_plan = "free"

    subscription.plan = entitlement_plan
    subscription.status = status
    if provider_customer_id:
        subscription.provider_customer_id = provider_customer_id
    if provider_subscription_id:
        subscription.provider_subscription_id = provider_subscription_id

    organization.plan = entitlement_plan
    db.add(subscription)
    db.add(organization)
    return True


@router.post("/checkout")
def checkout(
    plan: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = plan.lower()
    if plan not in PLANS or plan == "free":
        raise HTTPException(400, "Select a paid plan")

    adapter = StripeAdapter(settings.stripe_secret_key)
    if not adapter.available():
        raise HTTPException(503, "Payment provider is not configured")

    organization = ensure_personal_organization(db, current_user)
    price_id = os.getenv(PRICE_ENV_BY_PLAN[plan])
    if not price_id:
        raise HTTPException(503, "Price is not configured")

    metadata = {
        "organization_id": str(organization.id),
        "username": current_user,
        "plan": plan,
    }
    checkout_args: dict[str, Any] = {
        "mode": "subscription",
        "line_items": [{"price": price_id, "quantity": 1}],
        "success_url": (
            f"{settings.public_base_url}/billing/success"
            "?session_id={CHECKOUT_SESSION_ID}"
        ),
        "cancel_url": f"{settings.public_base_url}/billing/cancel",
        "client_reference_id": str(organization.id),
        "metadata": metadata,
        # Checkout-session metadata is not automatically copied to the Stripe
        # subscription. Set both so later lifecycle webhooks remain resolvable.
        "subscription_data": {"metadata": metadata},
    }

    existing = (
        db.query(Subscription)
        .filter(Subscription.organization_id == organization.id)
        .order_by(Subscription.id.desc())
        .first()
    )
    if existing and existing.provider_customer_id:
        checkout_args["customer"] = existing.provider_customer_id

    session = adapter.create_checkout(**checkout_args)
    return {"checkout_url": session.url, "session_id": session.id}


@router.post("/webhook")
async def webhook(request: Request, db: Session = Depends(get_db)):
    payload = await request.body()
    signature = request.headers.get("stripe-signature")
    if not settings.stripe_webhook_secret:
        raise HTTPException(503, "Webhook secret is not configured")

    try:
        import stripe

        event = stripe.Webhook.construct_event(
            payload,
            signature,
            settings.stripe_webhook_secret,
        )
    except Exception as exc:
        raise HTTPException(400, f"Invalid webhook: {exc}") from exc

    event_id = _identifier(event.get("id"))
    if not event_id:
        raise HTTPException(400, "Webhook missing event id")

    if db.query(WebhookEvent).filter_by(event_id=event_id).first():
        return {"received": True, "duplicate": True}

    try:
        try:
            stored_payload = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            stored_payload = dict(event)

        webhook_event = WebhookEvent(
            id=event_id,
            provider="stripe",
            event_id=event_id,
            payload=stored_payload,
            processed=0,
        )
        db.add(webhook_event)
        db.flush()

        applied = apply_stripe_event(db, event)
        webhook_event.processed = 1
        db.commit()
    except IntegrityError:
        # A concurrent delivery may pass the initial lookup. The unique event
        # ID is the final idempotency guard.
        db.rollback()
        if db.query(WebhookEvent).filter_by(event_id=event_id).first():
            return {"received": True, "duplicate": True}
        raise

    return {"received": True, "applied": applied}


@router.post("/portal")
def billing_portal(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    organization = ensure_personal_organization(db, current_user)
    subscription = (
        db.query(Subscription)
        .filter(Subscription.organization_id == organization.id)
        .order_by(Subscription.id.desc())
        .first()
    )
    if not subscription or not subscription.provider_customer_id:
        raise HTTPException(
            409,
            "No payment-provider customer exists for this workspace yet.",
        )

    adapter = StripeAdapter(settings.stripe_secret_key)
    if not adapter.available():
        raise HTTPException(503, "Payment provider is not configured")
    session = adapter.create_billing_portal(
        subscription.provider_customer_id,
        settings.public_base_url,
    )
    return {"portal_url": session.url}


@router.get("/status")
def billing_status(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    organization = ensure_personal_organization(db, current_user)
    subscription = (
        db.query(Subscription)
        .filter(Subscription.organization_id == organization.id)
        .order_by(Subscription.id.desc())
        .first()
    )
    from app.enterprise.billing import shared
    from app.enterprise.billing.service import effective_plan

    return {
        "organization_id": organization.id,
        # The effective plan includes the shared Saker plan when Saker Code holds billing.
        "plan": effective_plan(db, current_user),
        # "saker" means one plan for both products, bought and managed in Saker Code.
        "managed_by": "saker" if shared.enabled() else "work",
        "status": subscription.status if subscription else "active",
        "provider_configured": bool(settings.stripe_secret_key),
        "customer_configured": bool(
            subscription and subscription.provider_customer_id
        ),
    }
