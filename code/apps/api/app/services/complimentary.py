"""Complimentary plans for named people (the owner, testers, partners).

Set COMPLIMENTARY_PLANS to a comma-separated list of email:plan pairs, for example
"owner@example.com:max,tester@example.com:pro". Those people get that plan without paying,
in Saker Code and, through the entitlements endpoint, in Saker Work. Paid subscriptions are
never downgraded by this; it only raises a plan.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import PlanTier, User

_RANK = {PlanTier.free: 0, PlanTier.key: 1, PlanTier.pro: 2, PlanTier.team: 3, PlanTier.max: 4, PlanTier.ultra: 5, PlanTier.enterprise: 6}


def complimentary_plan(email: str | None) -> PlanTier | None:
    if not email:
        return None
    wanted = email.strip().lower()
    for entry in (get_settings().complimentary_plans or "").split(","):
        address, _, plan = entry.strip().partition(":")
        if address.strip().lower() == wanted and plan.strip():
            try:
                return PlanTier(plan.strip().lower())
            except ValueError:
                return None
    return None


def apply(db: Session, user: User) -> User:
    """Raises the user's plan to their complimentary plan, if they have one."""
    plan = complimentary_plan(user.email)
    if plan is not None and user.email_verified and _RANK.get(plan, 0) > _RANK.get(user.plan, 0):
        user.plan = plan
        db.commit()
        db.refresh(user)
        from app.services.credits import sync_plan_grant

        sync_plan_grant(db, user)  # the new plan's credits apply right away
    return user
