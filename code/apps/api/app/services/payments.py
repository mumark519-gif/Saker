"""Payments through Paddle Billing (merchant of record): checkout, plan changes, portal, webhooks.

Paddle sells the subscription, collects tax worldwide and pays Saker out. One price for the whole
world. Saker Code holds the plan; Saker Work reads it from here.

Checkout: the API creates a Paddle transaction for the plan's price and returns its checkout URL.
Paddle builds that URL from the "default payment link" set in the Paddle dashboard, which must be
``APP_BASE_URL/checkout`` (a page in the web app that loads Paddle.js and opens the checkout).

Webhooks are verified with the ``Paddle-Signature`` header (HMAC-SHA256 of ``ts:body``) and only
then change a plan. The browser never decides a plan.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import BillingEvent, PlanTier, Subscription, User
from app.services.credits import sync_plan_grant

logger = logging.getLogger(__name__)

# Plans people can buy now, and every plan a live subscription can be on (Key is no longer sold but still renews).
SOLD_PLANS = ("pro", "max", "ultra", "team")
PAID_PLANS = ("key", *SOLD_PLANS)
SIGNATURE_TOLERANCE_SECONDS = 300
ACTIVE_STATUSES = {"active", "trialing"}


class BillingError(RuntimeError):
    """A billing problem with a message that is safe to show the user."""


def configured() -> bool:
    s = get_settings()
    return s.billing_provider == "paddle" and bool(s.paddle_api_key)


def _api_base() -> str:
    return "https://sandbox-api.paddle.com" if get_settings().paddle_environment == "sandbox" else "https://api.paddle.com"


def price_ids() -> dict[tuple[str, str], str]:
    """(plan, interval) -> Paddle price ID, from settings. Empty IDs are left out."""
    s = get_settings()
    raw = {
        ("key", "month"): s.paddle_price_key,
        ("key", "year"): s.paddle_price_key_yearly,
        ("pro", "month"): s.paddle_price_pro,
        ("pro", "year"): s.paddle_price_pro_yearly,
        ("max", "month"): s.paddle_price_max,
        ("max", "year"): s.paddle_price_max_yearly,
        ("ultra", "month"): s.paddle_price_ultra,
        ("ultra", "year"): s.paddle_price_ultra_yearly,
        ("team", "month"): s.paddle_price_team,
        ("team", "year"): s.paddle_price_team_yearly,
    }
    out = {k: v for k, v in raw.items() if v}
    for key, pid in _found.items():
        out.setdefault(key, pid)
    return out


def plan_for_price(price_id: str | None) -> str | None:
    for (plan, _), pid in price_ids().items():
        if pid and pid == price_id:
            return plan
    if price_id and configured():
        # A price this process hasn't seen yet (made in Paddle, or by another server): look it up once.
        try:
            _discover(force=True)
        except BillingError:
            return None
        for (plan, _), pid in price_ids().items():
            if pid == price_id:
                return plan
    return None


# --------------------------------------------------------------------------------------------
# Prices that aren't set in the environment: found in Paddle, or made there once
# --------------------------------------------------------------------------------------------
# PADDLE_PRICE_* settings win. For a plan without one (Ultra, at first), Saker looks in the Paddle catalog for a
# price it made before (custom_data.saker_plan) or a product named for the plan at the plan's price, and if there
# is none it creates the product and its monthly and yearly prices. So a new plan can be sold without setup.
_found: dict[tuple[str, str], str] = {}
_products: dict[str, str] = {}  # plan -> Paddle product, so a missing price joins the plan's existing product
_checked_at = 0.0
DISCOVER_EVERY_SECONDS = 600


def _expected_cents(plan: str, interval: str) -> int | None:
    from app.services.plans import PLAN_CATALOG

    info = PLAN_CATALOG.get(plan) or {}
    cents = info.get("price_month_cents" if interval == "month" else "price_year_cents")
    return int(cents) if cents else None


def _all_prices() -> list[dict[str, Any]]:
    prices: list[dict[str, Any]] = []
    after = ""
    for _ in range(10):
        page = _request("GET", f"/prices?status=active&per_page=200&include=product{after}")
        items = page if isinstance(page, list) else []
        prices.extend(items)
        if len(items) < 200:
            break
        after = f"&after={quote(items[-1]['id'])}"
    return prices


def _discover(*, force: bool = False) -> None:
    global _checked_at
    if not configured() or (not force and time.monotonic() - _checked_at < DISCOVER_EVERY_SECONDS):
        return
    _checked_at = time.monotonic()
    for price in _all_prices():
        cycle = (price.get("billing_cycle") or {}).get("interval")
        if cycle not in {"month", "year"} or (price.get("billing_cycle") or {}).get("frequency", 1) != 1:
            continue
        tagged = (price.get("custom_data") or {}).get("saker_plan")
        product_name = str(((price.get("product") or {}).get("name")) or "").lower()
        amount = int(((price.get("unit_price") or {}).get("amount")) or 0)
        currency = ((price.get("unit_price") or {}).get("currency_code")) or ""
        for plan in SOLD_PLANS:
            if tagged == plan or (not tagged and plan in product_name.split() and currency == "USD"
                                  and amount == _expected_cents(plan, cycle)):
                _found.setdefault((plan, cycle), price["id"])
                if price.get("product_id"):
                    _products.setdefault(plan, price["product_id"])


def _create_plan_prices(plan: str) -> None:
    """Make the plan's product and its monthly and yearly prices in Paddle (one price for the whole world)."""
    from app.services.plans import PLAN_CATALOG

    info = PLAN_CATALOG[plan]
    name = f"Saker {info['name']}"
    if plan not in _products:
        product = _request("POST", "/products", {
            "name": name, "tax_category": "standard", "description": f"{name}: {info.get('tagline', '')}"[:200],
            "custom_data": {"saker_plan": plan},
        })
        if not isinstance(product, dict) or not product.get("id"):
            raise BillingError("That plan isn't on sale yet. Contact support to upgrade.")
        _products[plan] = product["id"]
    product = {"id": _products[plan]}
    for interval in ("month", "year"):
        cents = _expected_cents(plan, interval)
        if not cents or (plan, interval) in _found:
            continue
        price = _request("POST", "/prices", {
            "product_id": product["id"], "description": f"{name}, billed {'monthly' if interval == 'month' else 'yearly'}",
            "name": f"{name} ({'monthly' if interval == 'month' else 'yearly'})",
            "unit_price": {"amount": str(cents), "currency_code": "USD"},
            "billing_cycle": {"interval": interval, "frequency": 1},
            "custom_data": {"saker_plan": plan, "interval": interval},
        })
        if not isinstance(price, dict) or not price.get("id"):
            raise BillingError("That plan isn't on sale yet. Contact support to upgrade.")
        _found[(plan, interval)] = price["id"]
        logger.info("Created Paddle price for %s (%s): %s", plan, interval, price["id"])


_cannot_create = False  # the API key may not be allowed to create products; then prices go inline


def _line_item(plan: str, interval: str) -> dict[str, Any]:
    """The checkout item for a plan: its catalog price, or (when there is none and Saker can't make one) the same
    price inline in the transaction ("non-catalog"), which Paddle turns into a normal subscription."""
    from app.services.plans import PLAN_CATALOG

    global _cannot_create
    price: str | None = None
    if not _cannot_create:
        try:
            price = ensure_price(plan, interval)
        except BillingError:
            _cannot_create = True  # e.g. 403 "not authorized to create product": don't ask again
    else:
        price = price_ids().get((plan, interval))
    if price:
        return {"price_id": price, "quantity": 1}
    cents = _expected_cents(plan, interval)
    if not cents:
        raise BillingError("That plan isn't on sale yet. Contact support to upgrade.")
    name = f"Saker {PLAN_CATALOG[plan]['name']}"
    every = "monthly" if interval == "month" else "yearly"
    return {"quantity": 1, "price": {
        "name": f"{name} ({every})", "description": f"{name}, billed {every}",
        "unit_price": {"amount": str(cents), "currency_code": "USD"},
        "billing_cycle": {"interval": interval, "frequency": 1},
        "custom_data": {"saker_plan": plan, "interval": interval},
        "product": {"name": name, "tax_category": "standard", "custom_data": {"saker_plan": plan}},
    }}


def ensure_price(plan: str, interval: str) -> str | None:
    """The plan's price ID: from settings, found in Paddle, or created there."""
    configured_id = price_ids().get((plan, interval))
    if configured_id:
        return configured_id
    if plan not in SOLD_PLANS or not configured():
        return None
    _discover(force=True)
    if (plan, interval) not in _found and _expected_cents(plan, interval):
        _create_plan_prices(plan)
    return _found.get((plan, interval))


def _request(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    if not configured():
        raise BillingError("Payments aren't set up yet. Contact support to upgrade.")
    try:
        resp = httpx.request(
            method,
            _api_base() + path,
            json=body,
            headers={"Authorization": f"Bearer {get_settings().paddle_api_key}", "Content-Type": "application/json"},
            timeout=20.0,
        )
    except httpx.HTTPError as exc:
        raise BillingError("Couldn't reach the payment provider. Try again in a minute.") from exc
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400:
        detail = (data.get("error") or {}).get("detail") if isinstance(data, dict) else None
        logger.warning("Paddle %s %s failed (%s): %s", method, path, resp.status_code, detail or resp.text[:300])
        raise BillingError("The payment provider didn't accept that. Try again or contact support.")
    return data.get("data") if isinstance(data, dict) and "data" in data else data


# --------------------------------------------------------------------------------------------
# Actions started by the user
# --------------------------------------------------------------------------------------------


def create_checkout(db: Session, user: User, plan: str, interval: str = "month") -> dict[str, Any]:
    plan = plan.lower()
    if plan not in SOLD_PLANS:
        raise BillingError("Choose Pro, Max, Ultra or Team. Enterprise is arranged with our team.")
    body: dict[str, Any] = {
        "items": [_line_item(plan, interval)],
        # Copied to the subscription, so every later webhook knows whose plan it is.
        "custom_data": {"user_id": str(user.id), "plan": plan},
    }
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if sub and sub.provider == "paddle" and sub.provider_subscription_id and sub.status not in {"cancelled", "paused"}:
        raise BillingError("You already have a plan. Switch plans from Plans and billing instead.")
    customer_id = sub.provider_customer_id if sub and sub.provider == "paddle" and sub.provider_customer_id else None
    customer_id = customer_id or _customer_for(user)
    if customer_id:
        body["customer_id"] = customer_id
    txn = _request("POST", "/transactions", body)
    url = ((txn or {}).get("checkout") or {}).get("url")
    if not url:
        raise BillingError("Checkout didn't open. Set the default payment link in Paddle to APP_BASE_URL/checkout.")
    db.add(
        BillingEvent(
            user_id=user.id,
            kind="checkout_started",
            amount_cents=0,
            provider="paddle",
            provider_ref=txn.get("id"),
            meta={"plan": plan, "interval": interval},
        )
    )
    db.commit()
    return {"provider": "paddle", "checkout_url": url, "transaction_id": txn.get("id"), "plan": plan, "interval": interval}


# --------------------------------------------------------------------------------------------
# Extra usage, like Claude's: buy more when you reach a limit. Credits are spent only after a limit.
# --------------------------------------------------------------------------------------------
EXTRA_PACKS_USD = (10, 25, 50, 100)  # quick picks; any whole amount between EXTRA_MIN_USD and EXTRA_MAX_USD works
EXTRA_MIN_USD, EXTRA_MAX_USD = 5, 500
# What a dollar buys: model use at list price, less Paddle's fees and tax handling, so a pack never loses money.
EXTRA_VALUE_PER_DOLLAR = 0.85


def extra_credits_for(amount_usd: int) -> int:
    from app.services.plans import CREDITS_PER_DOLLAR

    return int(amount_usd * EXTRA_VALUE_PER_DOLLAR * CREDITS_PER_DOLLAR)


def buy_extra_usage(db: Session, user: User, amount_usd: int) -> dict[str, Any]:
    if not isinstance(amount_usd, int) or not EXTRA_MIN_USD <= amount_usd <= EXTRA_MAX_USD:
        raise BillingError(f"Choose a whole amount from ${EXTRA_MIN_USD} to ${EXTRA_MAX_USD} of extra usage.")
    credits = extra_credits_for(amount_usd)
    body: dict[str, Any] = {
        "items": [{"quantity": 1, "price": {
            "name": f"Saker extra usage (${amount_usd})", "description": f"${amount_usd} of extra usage for Saker and Saker Code",
            "unit_price": {"amount": str(amount_usd * 100), "currency_code": "USD"},
            "product": {"name": "Saker extra usage", "tax_category": "standard"},
        }}],
        "custom_data": {"user_id": str(user.id), "kind": "extra_usage", "credits": credits, "usd": amount_usd},
    }
    customer_id = _customer_for(user)
    if customer_id:
        body["customer_id"] = customer_id
    txn = _request("POST", "/transactions", body)
    url = ((txn or {}).get("checkout") or {}).get("url")
    if not url:
        raise BillingError("Checkout didn't open. Try again in a minute.")
    url += ("&" if "?" in url else "?") + f"extra={amount_usd}"  # the checkout page shows it as extra usage
    db.add(BillingEvent(user_id=user.id, kind="extra_usage_started", amount_cents=0, provider="paddle",
                        provider_ref=txn.get("id"), meta={"usd": amount_usd, "credits": credits}))
    db.commit()
    return {"checkout_url": url, "transaction_id": txn.get("id"), "credits": credits}


def _grant_extra(db: Session, user: User, data: dict[str, Any]) -> bool:
    """A paid extra-usage transaction: add its credits once."""
    from app.models import CreditTransaction
    from app.services.credits import ensure_wallet

    custom = data.get("custom_data") or {}
    credits = int(custom.get("credits") or 0)
    key = f"extra:{data.get('id')}"
    if credits <= 0 or db.query(CreditTransaction).filter(CreditTransaction.idempotency_key == key).first():
        return False
    wallet = ensure_wallet(db, user)
    wallet.balance = int(wallet.balance or 0) + credits
    db.add(CreditTransaction(user_id=user.id, kind="extra_usage", amount=credits, balance_after=wallet.balance,
                             idempotency_key=key, meta={"usd": custom.get("usd"), "transaction_id": data.get("id")}))
    return True


def _customer_for(user: User) -> str | None:
    """The person's Paddle customer (found by email, or created), so checkout knows who's paying."""
    email = (user.email or "").strip().lower()
    if not email:
        return None
    try:
        found = _request("GET", f"/customers?email={quote(email)}")
        if isinstance(found, list) and found:
            return found[0].get("id")
        made = _request("POST", "/customers", {"email": email, "name": (user.name or None)})
        return (made or {}).get("id")
    except BillingError:
        return None  # checkout still works; Paddle just asks for the email


def _active_subscription(db: Session, user: User) -> Subscription:
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub or sub.provider != "paddle" or not sub.provider_subscription_id:
        raise BillingError("You don't have a paid plan to change yet.")
    return sub


def _sold_plan(plan: str) -> str:
    plan = (plan or "").lower()
    if plan not in SOLD_PLANS:
        raise BillingError("Choose Pro, Max, Ultra or Team. Enterprise is arranged with our team.")
    return plan


def change_plan(db: Session, user: User, plan: str, interval: str = "month") -> dict[str, Any]:
    plan = _sold_plan(plan)
    sub = _active_subscription(db, user)
    body = _change_body(plan, interval)
    # The plan travels with the subscription, so the webhook knows it even for an inline price.
    body["custom_data"] = {"user_id": str(user.id), "plan": plan}
    _request("PATCH", f"/subscriptions/{sub.provider_subscription_id}", body)
    # The plan itself changes when Paddle's subscription.updated webhook arrives.
    return {"ok": True, "plan": plan, "pending": True}


def _change_body(plan: str, interval: str) -> dict[str, Any]:
    return {"items": [_line_item(plan, interval)], "proration_billing_mode": "prorated_immediately"}


def preview_change(db: Session, user: User, plan: str, interval: str = "month") -> dict[str, Any]:
    """What switching would cost today (prorated) and what renewals will cost after."""
    plan = _sold_plan(plan)
    sub = _active_subscription(db, user)
    data = _request("PATCH", f"/subscriptions/{sub.provider_subscription_id}/preview", _change_body(plan, interval))
    today = ((data or {}).get("immediate_transaction") or {}).get("details", {}).get("totals", {})
    after = (data or {}).get("recurring_transaction_details", {}).get("totals", {})
    credit = ((data or {}).get("update_summary") or {}).get("credit", {}).get("amount")
    return {
        "currency": (data or {}).get("currency_code") or "USD",
        "due_today": int(today.get("grand_total") or 0),
        "credit": int(credit or 0),
        "renews_at": int(after.get("grand_total") or 0),
        "next_billed_at": (data or {}).get("next_billed_at"),
    }


def resume(db: Session, user: User) -> dict[str, Any]:
    """Undo a cancellation that hasn't taken effect yet."""
    sub = _active_subscription(db, user)
    _request("PATCH", f"/subscriptions/{sub.provider_subscription_id}", {"scheduled_change": None})
    sub.status = "active"
    db.commit()
    return {"ok": True, "status": "active"}


def live_subscription(db: Session, user: User) -> dict[str, Any] | None:
    """Details from Paddle for the plans page: billing cycle, next payment, card update link."""
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not configured() or not sub or sub.provider != "paddle" or not sub.provider_subscription_id:
        return None
    try:
        data = _request("GET", f"/subscriptions/{sub.provider_subscription_id}")
    except BillingError:
        return None
    items = data.get("items") or []
    price = (items[0] or {}).get("price") or {} if items else {}
    cycle = (price.get("billing_cycle") or {}).get("interval") or (data.get("billing_cycle") or {}).get("interval")
    nxt = data.get("next_transaction") or {}
    amount = ((nxt.get("details") or {}).get("totals") or {}).get("grand_total")
    return {
        "status": data.get("status"),
        "interval": cycle,
        "next_billed_at": data.get("next_billed_at"),
        "next_amount": int(amount) if amount is not None else None,
        "currency": data.get("currency_code"),
        "cancels_at": (data.get("scheduled_change") or {}).get("effective_at")
        if (data.get("scheduled_change") or {}).get("action") == "cancel" else None,
        "update_payment_url": (data.get("management_urls") or {}).get("update_payment_method"),
    }


def receipt_url(db: Session, user: User, transaction_id: str) -> str:
    """A link to the PDF invoice for one of this person's payments."""
    owned = db.query(BillingEvent).filter(
        BillingEvent.user_id == user.id, BillingEvent.provider == "paddle",
    ).all()
    if not any((e.meta or {}).get("transaction_id") == transaction_id for e in owned):
        raise BillingError("That receipt isn't on your account.")
    data = _request("GET", f"/transactions/{transaction_id}/invoice")
    url = (data or {}).get("url")
    if not url:
        raise BillingError("The receipt isn't ready yet. Try again in a minute.")
    return url


def cancel(db: Session, user: User) -> dict[str, Any]:
    sub = _active_subscription(db, user)
    _request("POST", f"/subscriptions/{sub.provider_subscription_id}/cancel", {"effective_from": "next_billing_period"})
    sub.status = "cancelling"
    db.commit()
    # Paid access lasts until the period ends; subscription.canceled moves the user to Free.
    return {"ok": True, "status": "cancelling", "until": sub.current_period_end.isoformat() if sub.current_period_end else None}


def cancel_now(subscription_id: str) -> None:
    """Stop a subscription immediately (used when someone deletes their account)."""
    _request("POST", f"/subscriptions/{subscription_id}/cancel", {"effective_from": "immediately"})


def portal_url(db: Session, user: User) -> str:
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub or sub.provider != "paddle" or not sub.provider_customer_id:
        raise BillingError("You don't have a paid plan to manage yet.")
    body = {"subscription_ids": [sub.provider_subscription_id]} if sub.provider_subscription_id else {}
    data = _request("POST", f"/customers/{sub.provider_customer_id}/portal-sessions", body)
    url = (((data or {}).get("urls") or {}).get("general") or {}).get("overview")
    if not url:
        raise BillingError("Couldn't open the billing portal. Try again.")
    return url


# --------------------------------------------------------------------------------------------
# Webhooks
# --------------------------------------------------------------------------------------------


def verify_signature(payload: bytes, header: str | None, secret: str, *, now: float | None = None) -> None:
    if not secret:
        raise BillingError("PADDLE_WEBHOOK_SECRET is not set")
    parts = dict(p.split("=", 1) for p in (header or "").split(";") if "=" in p)
    ts, h1 = parts.get("ts"), parts.get("h1")
    if not ts or not h1:
        raise BillingError("Missing Paddle-Signature")
    try:
        age = abs((now or time.time()) - int(ts))
    except ValueError as exc:
        raise BillingError("Bad Paddle-Signature timestamp") from exc
    if age > SIGNATURE_TOLERANCE_SECONDS:
        raise BillingError("Paddle-Signature is too old")
    expected = hmac.new(secret.encode(), f"{ts}:".encode() + payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, h1):
        raise BillingError("Paddle-Signature doesn't match")


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _user_for(db: Session, data: dict[str, Any]) -> User | None:
    custom = data.get("custom_data") or {}
    if custom.get("user_id"):
        try:
            return db.get(User, uuid.UUID(str(custom["user_id"])))
        except ValueError:
            return None
    sub_id = data.get("subscription_id") or (data.get("id") if str(data.get("id", "")).startswith("sub_") else None)
    if sub_id:
        sub = db.query(Subscription).filter(Subscription.provider_subscription_id == sub_id).first()
        if sub:
            return db.get(User, sub.user_id)
    return None


def _set_plan(db: Session, user: User, plan: PlanTier, **fields: Any) -> Subscription:
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub:
        sub = Subscription(user_id=user.id, provider="paddle", status="active", plan=plan)
        db.add(sub)
    sub.provider = "paddle"
    for key, value in fields.items():
        if value is not None:
            setattr(sub, key, value)
    if user.plan != plan:
        user.plan = plan
        sub.plan = plan
        sync_plan_grant(db, user)
    sub.plan = plan
    return sub


def handle_webhook(db: Session, payload: bytes, signature: str | None) -> dict[str, Any]:
    verify_signature(payload, signature, get_settings().paddle_webhook_secret)
    event = json.loads(payload)
    etype = str(event.get("event_type") or "")
    event_id = str(event.get("event_id") or "")
    data = event.get("data") or {}

    if event_id and db.query(BillingEvent).filter(BillingEvent.provider == "paddle", BillingEvent.provider_ref == event_id).first():
        return {"ok": True, "duplicate": True}

    user = _user_for(db, data)
    applied = False
    if user is None:
        logger.info("Paddle %s for an unknown customer (%s)", etype, event_id)
    elif etype.startswith("subscription."):
        status = str(data.get("status") or "")
        items = data.get("items") or []
        price_id = ((items[0] or {}).get("price") or {}).get("id") if items else None
        plan_code = plan_for_price(price_id) or (data.get("custom_data") or {}).get("plan")
        period_end = _parse_time(((data.get("current_billing_period") or {}).get("ends_at")))
        fields = {
            "provider_subscription_id": data.get("id"),
            "provider_customer_id": data.get("customer_id"),
            "current_period_end": period_end,
        }
        if etype == "subscription.canceled" or status == "canceled":
            sub = _set_plan(db, user, PlanTier.free, **fields)
            sub.status = "cancelled"
            sub.current_period_end = None
        elif status in ACTIVE_STATUSES and plan_code in PAID_PLANS:
            sub = _set_plan(db, user, PlanTier(plan_code), **fields)
            scheduled = (data.get("scheduled_change") or {}).get("action")
            sub.status = "cancelling" if scheduled == "cancel" else "active"
        elif status == "past_due":
            # Paddle retries the payment; keep access while it does, but show the problem.
            sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
            if sub:
                sub.status = "past_due"
        elif status == "paused":
            sub = _set_plan(db, user, PlanTier.free, **fields)
            sub.status = "paused"
        applied = True
    elif etype == "transaction.payment_failed":
        sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
        if sub and sub.status in {"active", "cancelling"}:
            sub.status = "past_due"  # Paddle retries and emails the customer; we show a banner meanwhile
        applied = True
    elif etype == "transaction.completed" and (data.get("custom_data") or {}).get("kind") == "extra_usage":
        applied = _grant_extra(db, user, data)
    elif etype == "transaction.completed":
        plan_code = (data.get("custom_data") or {}).get("plan")
        if data.get("subscription_id") and plan_code in PAID_PLANS:
            _set_plan(
                db,
                user,
                PlanTier(plan_code),
                provider_subscription_id=data.get("subscription_id"),
                provider_customer_id=data.get("customer_id"),
            ).status = "active"
        applied = True

    if user is not None:
        totals = ((data.get("details") or {}).get("totals") or {}) if etype.startswith("transaction.") else {}
        try:
            amount = int(totals.get("grand_total") or 0)
        except (TypeError, ValueError):
            amount = 0
        db.add(
            BillingEvent(
                user_id=user.id,
                kind=etype or "paddle_event",
                amount_cents=amount,
                currency=str(data.get("currency_code") or "USD").lower(),
                provider="paddle",
                provider_ref=event_id or None,
                meta={"status": data.get("status"), "applied": applied,
                      "transaction_id": data.get("id") if etype.startswith("transaction.") else data.get("transaction_id"),
                      "plan": (data.get("custom_data") or {}).get("plan") or plan_for_price(
                          (((data.get("items") or [{}])[0] or {}).get("price") or {}).get("id")),
                      "origin": data.get("origin")},
            )
        )
    db.commit()
    return {"ok": True, "type": etype, "applied": applied}
