"""Read the shared Saker plan from Saker Code's billing.

Saker sells one plan for Saker Work and Saker Code. Saker Code runs checkout
and keeps the subscription; Saker Work asks it for a person's plan by their
verified email. Results are cached briefly, and any failure falls back to the
plan stored in Saker Work, so an outage never grants or removes access on its
own.
"""
from __future__ import annotations

import logging
import time

import httpx
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import User

logger = logging.getLogger(__name__)

# Saker Code plan code -> Saker Work plan code. Key is no longer sold; people who still pay for it keep paid features
# (their usage on Saker's models is Free-sized, and their own keys are unlimited).
PLAN_MAP = {"free": "free", "trial": "free", "key": "pro", "pro": "pro", "max": "max", "ultra": "ultra",
            "team": "business", "enterprise": "enterprise"}
CACHE_SECONDS = 15
_cache: dict[str, tuple[float, dict]] = {}


def enabled() -> bool:
    return bool(settings.saker_billing_api_url and settings.saker_internal_token)


def _email(db: Session, username: str) -> str | None:
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.email or not user.email_verified:
        return None
    return user.email.strip().lower()


def entitlement(db: Session, username: str, *, fresh: bool = False) -> dict | None:
    """The person's plan and usage limits from Saker Code ({"plan", "status", "usage"}), or None when unavailable."""
    if not enabled():
        return None
    email = _email(db, username)
    if email is None:
        return None
    hit = _cache.get(email)
    if hit and hit[0] > time.monotonic() and not fresh:
        return hit[1]
    try:
        response = httpx.get(
            f"{settings.saker_billing_api_url.rstrip('/')}/api/internal/entitlements",
            params={"email": email},
            headers={"X-Saker-Internal-Token": settings.saker_internal_token},
            timeout=3.0,
        )
        response.raise_for_status()
        body = response.json()
    except Exception as exc:  # noqa: BLE001 - never let billing lookups break a request
        logger.warning("Shared plan lookup failed: %s", exc)
        # Saker Code restarting must not look like a lost plan: keep the last known answer.
        return hit[1] if hit else None
    body = {**body, "plan": PLAN_MAP.get(str(body.get("plan", "free")), "free")}
    _cache[email] = (time.monotonic() + CACHE_SECONDS, body)
    return body


def shared_plan(db: Session, username: str) -> str | None:
    """Return the Work plan from shared billing, or None when unavailable."""
    body = entitlement(db, username)
    return body["plan"] if body else None


def report_usage(db: Session, username: str, cost_usd: float, key: str, meta: dict | None = None) -> dict | None:
    """Count Work's model use in the shared pool. Returns the person's usage afterwards, or None if Code is
    unreachable (the use is retried with the same key next time, so it is counted once)."""
    if not enabled() or cost_usd <= 0:
        return None
    email = _email(db, username)
    if email is None:
        return None
    try:
        response = httpx.post(
            f"{settings.saker_billing_api_url.rstrip('/')}/api/internal/usage",
            json={"email": email, "cost_usd": round(cost_usd, 6), "idempotency_key": key, "meta": meta or {}},
            headers={"X-Saker-Internal-Token": settings.saker_internal_token},
            timeout=5.0,
        )
        response.raise_for_status()
        usage = response.json().get("usage")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Reporting Work usage failed: %s", exc)
        return None
    hit = _cache.get(email)
    if hit and usage is not None:
        _cache[email] = (hit[0], {**hit[1], "usage": usage})
    return usage


def code_account_export(email: str) -> dict | None:
    """The person's Saker Code data for a combined export. None when Saker Code isn't connected."""
    if not enabled() or not email:
        return None
    response = httpx.get(
        f"{settings.saker_billing_api_url.rstrip('/')}/api/internal/accounts/export",
        params={"email": email.strip().lower()},
        headers={"X-Saker-Internal-Token": settings.saker_internal_token},
        timeout=20.0,
    )
    response.raise_for_status()
    body = response.json()
    return body.get("data") if body.get("found") else {}


def delete_code_account(email: str) -> None:
    """Delete the person's Saker Code account too (it also stops their subscription). Raises on failure."""
    if not enabled() or not email:
        return
    response = httpx.post(
        f"{settings.saker_billing_api_url.rstrip('/')}/api/internal/accounts/delete",
        json={"email": email.strip().lower()},
        headers={"X-Saker-Internal-Token": settings.saker_internal_token},
        timeout=30.0,
    )
    response.raise_for_status()


def _post(path: str, body: dict) -> dict:
    response = httpx.post(f"{settings.saker_billing_api_url.rstrip('/')}{path}", json=body,
                          headers={"X-Saker-Internal-Token": settings.saker_internal_token}, timeout=20.0)
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except Exception:  # noqa: BLE001
            detail = None
        raise BillingUnavailable(str(detail) if isinstance(detail, str) else "Checkout couldn't start. Try again in a moment.")
    return response.json()


class BillingUnavailable(RuntimeError):
    pass


# Saker Work plan code -> Saker Code plan code, for buying.
BUY_MAP = {"pro": "pro", "max": "max", "ultra": "ultra", "business": "team", "team": "team"}


def checkout(db: Session, username: str, plan: str, interval: str, return_url: str) -> dict:
    """Start buying (or switch to) a plan for this person, without leaving Saker Work's flow."""
    email = _email(db, username)
    if email is None:
        raise BillingUnavailable("Verify your email first, then choose a plan.")
    out = _post("/api/internal/billing/checkout", {"email": email, "plan": BUY_MAP.get(plan, plan), "interval": interval,
                                                   "return_url": return_url})
    _cache.pop(email, None)
    return out


def extra_usage(db: Session, username: str, usd: int, return_url: str) -> dict:
    """Buy extra usage (spent only after a limit is reached), paid in Saker Code's checkout."""
    email = _email(db, username)
    if email is None:
        raise BillingUnavailable("Verify your email first.")
    out = _post("/api/internal/billing/extra-usage", {"email": email, "usd": int(usd), "return_url": return_url})
    _cache.pop(email, None)
    return out


def portal(db: Session, username: str) -> str:
    email = _email(db, username)
    if email is None:
        raise BillingUnavailable("Verify your email first.")
    return str(_post("/api/internal/billing/portal", {"email": email}).get("url") or "")
