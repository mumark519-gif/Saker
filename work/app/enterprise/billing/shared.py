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

# Saker Code plan code -> Saker Work plan code.
# "key" is Saker Code's bring-your-own-key plan; Work runs on Saker's models, so it has no Work tasks.
# "trial" is the 7-day trial new accounts start with; "free" means the trial ended and no plan was chosen.
PLAN_MAP = {"free": "free", "trial": "trial", "key": "free", "pro": "pro", "max": "max", "ultra": "max", "team": "business", "enterprise": "enterprise"}
CACHE_SECONDS = 60
_cache: dict[str, tuple[float, str]] = {}


def enabled() -> bool:
    return bool(settings.saker_billing_api_url and settings.saker_internal_token)


def shared_plan(db: Session, username: str) -> str | None:
    """Return the Work plan from shared billing, or None when unavailable."""
    if not enabled():
        return None
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.email or not user.email_verified:
        return None
    email = user.email.strip().lower()
    hit = _cache.get(email)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    try:
        response = httpx.get(
            f"{settings.saker_billing_api_url.rstrip('/')}/api/internal/entitlements",
            params={"email": email},
            headers={"X-Saker-Internal-Token": settings.saker_internal_token},
            timeout=3.0,
        )
        response.raise_for_status()
        plan = PLAN_MAP.get(str(response.json().get("plan", "free")), "free")
    except Exception as exc:  # noqa: BLE001 - never let billing lookups break a request
        logger.warning("Shared plan lookup failed: %s", exc)
        # Saker Code restarting must not look like a lost plan: keep the last known answer.
        return hit[1] if hit else None
    _cache[email] = (time.monotonic() + CACHE_SECONDS, plan)
    return plan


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
