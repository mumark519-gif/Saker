"""Usage limits for Saker Work, shared with Saker Code.

Saker's plans work like Claude's and ChatGPT's: one pool for both products, with a limit per 5-hour session and
a limit per week. Saker Code keeps the pool (code/apps/api/app/services/usage_limits.py). Work reports what each
model call cost (report()) and checks the person's standing before starting work (require_task_available()).

When Work runs without Saker Code (local development), there are no usage limits; each task still has its own
hard compute cap (work_v1_budget), so nothing can run away.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.enterprise.billing import shared
from app.enterprise.billing.service import effective_plan
from app.models import WorkJob

log = logging.getLogger(__name__)

class LimitReached(PermissionError):
    """A 5-hour or weekly limit is reached; the message says when it resets."""


ACTIVE = {"pending", "planning", "running", "verifying", "waiting_approval", "waiting_input", "paused"}


def summary(db: Session, username: str) -> dict:
    """Plan and usage for the usage dial and Settings."""
    body = shared.entitlement(db, username) or {}
    usage = body.get("usage")
    running = db.query(WorkJob).filter(WorkJob.username == username, WorkJob.status.in_(ACTIVE)).count()
    return {
        "plan": body.get("plan") or effective_plan(db, username),
        "plan_name": (usage or {}).get("plan_name"),
        "connected": usage is not None,
        "session": (usage or {}).get("session"),
        "weekly": (usage or {}).get("weekly"),
        "extra_credits": (usage or {}).get("extra_credits", 0),
        "blocked": (usage or {}).get("blocked"),
        "message": (usage or {}).get("message"),
        "in_progress": running,
    }


def require_task_available(db: Session, username: str) -> None:
    """Raise PermissionError with a plain message when a 5-hour or weekly limit is reached."""
    body = shared.entitlement(db, username, fresh=True)
    usage = (body or {}).get("usage") or {}
    if usage.get("blocked"):
        raise LimitReached(usage.get("message") or "You've reached your usage limit for now.")


def report(db: Session, job: WorkJob, state: dict, total_cost_usd: float) -> dict | None:
    """Count what this task has used since the last report in the shared pool.

    ``state`` is the task's saved agent state: it remembers how much was already counted, so a report that
    failed (Saker Code restarting) is simply included in the next one. Returns the person's usage, or None.
    """
    counted = float(state.get("usage_reported_usd") or 0)
    delta = round(total_cost_usd - counted, 6)
    if delta <= 0:
        return None
    number = int(state.get("usage_reports") or 0) + 1
    usage = shared.report_usage(db, job.username, delta, f"{job.id}:{number}",
                                meta={"task": job.id, "kind": job.kind or "agent"})
    if usage is not None:
        state["usage_reported_usd"] = round(counted + delta, 6)
        state["usage_reports"] = number
    return usage
