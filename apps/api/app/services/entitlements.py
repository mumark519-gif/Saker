from __future__ import annotations

from app.models import PlanTier, User

# Monthly soft limits (tokens). Enterprise is high but finite until negotiated.
PLAN_LIMITS: dict[PlanTier, dict[str, int]] = {
    PlanTier.free: {"tokens_month": 200_000, "agent_tasks_day": 10, "projects": 3},
    PlanTier.pro: {"tokens_month": 2_000_000, "agent_tasks_day": 100, "projects": 50},
    PlanTier.max: {"tokens_month": 10_000_000, "agent_tasks_day": 500, "projects": 200},
    PlanTier.enterprise: {"tokens_month": 100_000_000, "agent_tasks_day": 5_000, "projects": 10_000},
}


def limits_for(user: User) -> dict[str, int]:
    return dict(PLAN_LIMITS[user.plan])
