"""Monthly task allowance where only verified work counts.

A task uses the allowance only when it finishes with proof. It counts as one
task if it used up to TASK_UNIT_USD of model and tool cost, and as 2 to 5 tasks
if it used more (each task is capped at 5 units by work_v1_budget). Tasks
that fail verification, fail, or are cancelled are not charged. Tasks that are
still running hold a unit until they finish, so a burst of parallel tasks
can't overshoot the allowance. A fair-use cap on started tasks (twice the
allowance) stops endless failing tasks from running free.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.enterprise.billing.service import effective_plan
from app.models import WorkJob

# Verified tasks per month. Each task also has its own hard compute cap
# (see work_v1_budget.DEFAULT_BUDGET), so a single task can't run away.
# Sized so a fully used plan still covers model costs (see code/apps/api/app/services/plans.py).
TASK_ALLOWANCE = {"free": 0, "trial": 5, "pro": 60, "max": 250, "business": 100, "enterprise": 10000}
FAIR_USE_MULTIPLIER = 2
TASK_UNIT_USD = 0.15
MAX_UNITS_PER_TASK = 5


def task_units(job: WorkJob) -> int:
    """How many tasks a verified job counts as, from what it actually used."""
    try:
        cost = float((job.consumed_json or {}).get("total_cost_usd") or 0)
    except (TypeError, ValueError):
        cost = 0.0
    return min(MAX_UNITS_PER_TASK, max(1, math.ceil(round(cost / TASK_UNIT_USD, 6))))
ACTIVE = {"pending", "planning", "running", "verifying", "waiting_approval", "waiting_input", "paused"}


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
    from app.services.outcome_review import counts_toward_plan
    from app.services.work_proof import completion_proof_available

    plan = effective_plan(db, username)
    allowance = TASK_ALLOWANCE.get(plan, TASK_ALLOWANCE["free"])
    start = _month_start()
    jobs = [job for job in db.query(WorkJob).filter(WorkJob.username == username).all()
            if (_aware(job.created_at) or start) >= start]
    verified = used = in_progress = not_charged = 0
    for job in jobs:
        if job.status in ACTIVE:
            in_progress += 1
        elif job.status == "completed" and job.kind == "agent":
            # Agent tasks count when they finish, by what they actually used.
            verified += 1
            used += task_units(job)
        elif job.status == "completed" and completion_proof_available(db, job) and counts_toward_plan(job):
            verified += 1
            used += task_units(job)
        else:
            not_charged += 1
    return {
        "plan": plan,
        "allowance": allowance,
        "verified": verified,
        "used": used,
        "task_unit_usd": TASK_UNIT_USD,
        "in_progress": in_progress,
        "not_charged": not_charged,
        "remaining": max(allowance - used - in_progress, 0),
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
