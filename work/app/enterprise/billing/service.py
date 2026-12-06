"""Billing domain helpers.

Payment-provider adapters live separately from Saker's entitlement model so a
provider can be changed without changing plans, usage, or authorization logic.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.enterprise.commercial import PLANS
from app.models import Membership, Organization, Subscription

CORE_FEATURES = frozenset({"chat", "read"})
PAID_FEATURES = frozenset({"work", "code", "agents", "connectors", "research", "generation"})
ENTERPRISE_FEATURES = frozenset({"enterprise_controls"})
ACTIVE_SUBSCRIPTION_STATUSES = frozenset({"active", "trialing"})


def get_plan(name: str) -> dict:
    return PLANS.get(str(name or "free").lower(), PLANS["free"])


def feature_allowed(plan: str, feature: str) -> bool:
    """Explicit named entitlements; unknown plans and features never grant access."""
    plan = str(plan or "").strip().lower()
    if plan not in PLANS:
        return False
    if feature in CORE_FEATURES:
        return True
    if feature in ENTERPRISE_FEATURES:
        return plan == "enterprise"
    return feature in PAID_FEATURES and plan != "free"


def effective_plan(db: Session, username: str, organization_id: str | None = None) -> str:
    """Resolve persisted membership and synchronized subscription without writes.

    No implicit workspace creation, trusting a caller's plan, or searching for
    whichever membership is paid. The default matches the existing first
    membership workspace selection, made deterministic by its primary key.
    """
    local = _local_plan(db, username, organization_id)
    if local == "free" and organization_id is None:
        from app.enterprise.billing.shared import shared_plan

        shared = shared_plan(db, username)
        if shared in PLANS:
            return shared
    return local


def _local_plan(db: Session, username: str, organization_id: str | None = None) -> str:
    query = db.query(Membership).filter(Membership.username == username)
    if organization_id is not None:
        query = query.filter(Membership.organization_id == organization_id)
    membership = query.populate_existing().order_by(Membership.id.asc()).first()
    if membership is None:
        return "free"
    organization = db.get(Organization, membership.organization_id, populate_existing=True)
    if organization is None or organization.plan not in PLANS:
        return "free"
    subscription = (db.query(Subscription).populate_existing().filter_by(organization_id=organization.id)
                    .order_by(Subscription.id.desc()).first())
    if (subscription is None or subscription.status not in ACTIVE_SUBSCRIPTION_STATUSES
            or subscription.plan != organization.plan):
        return "free"
    return organization.plan


def require_feature(db: Session, username: str, feature: str, organization_id: str | None = None) -> None:
    if not feature_allowed(effective_plan(db, username, organization_id), feature):
        plan = effective_plan(db, username, organization_id)
        if plan == "free":
            raise PermissionError("Your Saker trial has ended. Choose a plan to keep going.")
        raise PermissionError(f"A paid plan with {feature} access is required.")


def require_feature_http(db: Session, username: str, feature: str) -> None:
    """Use the shared policy at Saker's HTTP-facing admission boundaries."""
    try:
        require_feature(db, username, feature)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
