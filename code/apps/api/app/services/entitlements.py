from __future__ import annotations

from app.models import PlanTier, User

# Soft limits. Enterprise is high but finite until negotiated.
PLAN_LIMITS: dict[PlanTier, dict[str, int]] = {
    PlanTier.free: {
        "tokens_month": 200_000,
        "agent_tasks_day": 10,
        "projects": 3,
        "concurrent_tasks": 1,
        "max_execution_seconds": 600,
    },
    # Bring-your-own-key plan: model use is on the user's key, so limits cover Saker's machines.
    PlanTier.key: {
        "tokens_month": 200_000,
        "agent_tasks_day": 100,
        "projects": 50,
        "concurrent_tasks": 3,
        "max_execution_seconds": 1800,
    },
    PlanTier.pro: {
        "tokens_month": 2_000_000,
        "agent_tasks_day": 100,
        "projects": 50,
        "concurrent_tasks": 3,
        "max_execution_seconds": 1800,
    },
    PlanTier.max: {
        "tokens_month": 10_000_000,
        "agent_tasks_day": 500,
        "projects": 200,
        "concurrent_tasks": 8,
        "max_execution_seconds": 3600,
    },
    PlanTier.ultra: {
        "tokens_month": 40_000_000,
        "agent_tasks_day": 2_000,
        "projects": 500,
        "concurrent_tasks": 16,
        "max_execution_seconds": 7200,
    },
    PlanTier.team: {
        "tokens_month": 5_000_000,
        "agent_tasks_day": 300,
        "projects": 200,
        "concurrent_tasks": 5,
        "max_execution_seconds": 2400,
    },
    PlanTier.enterprise: {
        "tokens_month": 100_000_000,
        "agent_tasks_day": 5_000,
        "projects": 10_000,
        "concurrent_tasks": 25,
        "max_execution_seconds": 7200,
    },
}


def limits_for(user: User) -> dict[str, int]:
    from app.services.plans import trial_active

    limits = dict(PLAN_LIMITS[user.plan])
    if user.plan == PlanTier.free and not trial_active(user):
        # The trial has ended: nothing runs until a plan is chosen.
        limits.update({"tokens_month": 0, "agent_tasks_day": 0, "concurrent_tasks": 0})
    return limits
