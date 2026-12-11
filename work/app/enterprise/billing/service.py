"""Billing domain helpers.

Payment-provider adapters live separately from Saker's entitlement model so a
provider can be changed without changing plans, usage, or authorization logic.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.enterprise.commercial import PLANS
from app.models import Membership, Organization, Subscription

# Free is like Claude Free: you chat, and Saker answers (with web search and your attached files).
# Doing the work for you (its own browser and computer, files, code, scheduled tasks, connected apps) is paid.
CORE_FEATURES = frozenset({"chat", "read", "work", "code", "agents", "research", "generation"})
# Paid plans add Saker's computer, Gmail/Calendar/Drive and scheduled tasks (see Saker Code's plans.py).
PAID_FEATURES = frozenset({"computer", "connectors", "automation"})
# What Saker can use on Free: it answers, it doesn't act.
FREE_TOOLS = frozenset({"web_search", "web_fetch", "search_attachments", "remember", "forget", "ask_user", "search_past_chats", "phone_action"})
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


# Features that use models count against the shared 5-hour and weekly limits.
METERED_FEATURES = frozenset({"work", "agents", "research", "generation", "automation"})


def require_feature(db: Session, username: str, feature: str, organization_id: str | None = None) -> None:
    if feature_allowed(effective_plan(db, username, organization_id), feature):
        if feature in METERED_FEATURES:
            from app.services.work_usage import require_task_available

            require_task_available(db, username)
        return
    if feature == "computer":
        raise PermissionError("Saker doing the work for you, with its own browser and computer, comes with Pro and above.")
    if feature == "connectors":
        raise PermissionError("Gmail, Calendar and Drive come with Pro and above. Upgrade to connect them.")
    if feature == "automation":
        raise PermissionError("Scheduled tasks come with Pro and above. Upgrade to schedule work.")
    raise PermissionError("Your plan doesn't include this. Upgrade to use it.")


def require_feature_http(db: Session, username: str, feature: str) -> None:
    """Use the shared policy at Saker's HTTP-facing admission boundaries."""
    from app.services.work_usage import LimitReached

    try:
        require_feature(db, username, feature)
    except LimitReached as exc:
        raise HTTPException(429, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
