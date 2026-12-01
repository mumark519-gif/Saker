"""Monthly task allowance where only verified work counts.

A task uses one unit of the allowance only when it finishes with proof. Tasks
that fail verification, fail, or are cancelled are not charged. Tasks that are
still running hold a unit until they finish, so a burst of parallel tasks
can't overshoot the allowance. A fair-use cap on started tasks (twice the
allowance) stops endless failing tasks from running free.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.enterprise.billing.service import effective_plan
from app.models import WorkJob

# Verified tasks per month. Each task also has its own hard compute cap
# (see work_v1_budget.DEFAULT_BUDGET), so a single task can't run away.
TASK_ALLOWANCE = {"free": 0, "pro": 100, "max": 600, "business": 1000, "enterprise": 10000}
FAIR_USE_MULTIPLIER = 2
ACTIVE = {"pending", "planning", "running", "verifying", "waiting_approval", "paused"}


def _month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _next_month(start: datetime) -> datetime:
    return start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def summary(db: Session, username: str) -> dict:
    from app.services.work_proof import completion_proof_available

    plan = effective_plan(db, username)
    allowance = TASK_ALLOWANCE.get(plan, TASK_ALLOWANCE["free"])
    start = _month_start()
    jobs = [job for job in db.query(WorkJob).filter(WorkJob.username == username).all()
            if (_aware(job.created_at) or start) >= start]
    verified = in_progress = not_charged = 0
    for job in jobs:
        if job.status in ACTIVE:
            in_progress += 1
        elif job.status == "completed" and completion_proof_available(db, job):
            verified += 1
        else:
            not_charged += 1
    return {
        "plan": plan,
        "allowance": allowance,
        "verified": verified,
        "in_progress": in_progress,
        "not_charged": not_charged,
        "remaining": max(allowance - verified - in_progress, 0),
        "fair_use_limit": allowance * FAIR_USE_MULTIPLIER,
        "started": len(jobs),
        "resets_at": _next_month(start).isoformat(),
    }


def require_task_available(db: Session, username: str) -> None:
    usage = summary(db, username)
    if usage["allowance"] == 0:
        return  # plans without Work access get the paid-plan message from the entitlement check
    if usage["remaining"] <= 0:
        raise PermissionError(
            f"You've used this month's {usage['allowance']} verified tasks on the {usage['plan']} plan. "
            "Upgrade your plan or wait for the monthly reset. Tasks that didn't pass verification were not counted.")
    if usage["started"] >= usage["fair_use_limit"]:
        raise PermissionError(
            "You've started a lot of tasks that didn't finish with proof this month. "
            "Contact support to raise your limit.")
