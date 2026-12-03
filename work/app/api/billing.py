"""Saker Work billing endpoints.

Saker sells one plan for Saker Work and Saker Code, through Paddle, in Saker Code
(code/apps/api/app/services/payments.py). Work never takes payments itself:
checkout and the billing portal send people to Saker Code's plans page, and
Work reads the plan from Saker Code (app/enterprise/billing/shared.py).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.core.settings import settings
from app.database import get_db
from app.enterprise.commercial import PLANS, ensure_personal_organization
from app.models import Subscription

router = APIRouter(prefix="/billing", tags=["billing"])


def _plans_page() -> str:
    base = (settings.saker_code_public_url or "").rstrip("/")
    if not base:
        raise HTTPException(503, "Plans are managed in Saker Code, which isn't connected yet.")
    return f"{base}/app/settings/plans"


@router.post("/checkout")
def checkout(plan: str, current_user: str = Depends(get_current_user)):
    plan = plan.lower()
    if plan not in PLANS or plan == "free":
        raise HTTPException(400, "Select a paid plan")
    return {"checkout_url": f"{_plans_page()}?plan={plan}"}


@router.post("/portal")
def billing_portal(current_user: str = Depends(get_current_user)):
    return {"portal_url": _plans_page()}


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
        # The effective plan includes the shared Saker plan held by Saker Code.
        "plan": effective_plan(db, current_user),
        # "saker" means one plan for both products, bought and managed in Saker Code.
        "managed_by": "saker" if shared.enabled() else "work",
        "status": subscription.status if subscription else "active",
        "provider_configured": shared.enabled(),
        "customer_configured": shared.enabled(),
    }
