"""Shared database fencing for the canonical Work Run workers."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.enterprise.billing.service import effective_plan, feature_allowed
from app.models import WorkJob, WorkMission, WorkMissionRun

LEASE_SECONDS = 6
LEASE_RENEW_SECONDS = 1
TERMINAL = {"completed", "failed", "cancelled"}


class RunnerLeaseLost(Exception):
    """A superseded, stopped or unowned worker cannot persist Run results."""


def missing_execution_features(db: Session, job: WorkJob) -> list[str]:
    """Re-read paid access at a safe dispatch boundary, never from job inputs."""
    plan = effective_plan(db, job.username)
    required = ("work",)
    if "agent_definition" in (job.plan_json or {}):
        required = (*required, "agents")
    missing = [feature for feature in required if not feature_allowed(plan, feature)]
    if not missing:
        from app.services.work_usage import LimitReached, require_task_available

        try:
            require_task_available(db, job.username)
        except LimitReached:
            missing.append("usage_limit")  # pauses at the next safe boundary; resumes once the limit resets
    return missing


def observed_at() -> datetime:
    return datetime.now(timezone.utc)


def is_active(job: WorkJob) -> bool:
    expiry = job.runner_lease_expires_at
    if expiry is not None and expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return bool(job.runner_token and expiry and expiry > observed_at())


def mission_allows_execution():
    """Cancelled parent responsibility fences even partially reconciled Runs."""
    return ~select(WorkMissionRun.id).join(
        WorkMission, WorkMission.id == WorkMissionRun.mission_id,
    ).where(
        WorkMissionRun.job_id == WorkJob.id,
        WorkMissionRun.username == WorkJob.username,
        WorkMission.username == WorkJob.username,
        WorkMission.status == "cancelled",
    ).exists()


def claim(db: Session, job: WorkJob, *, states: set[str] | None = None) -> str:
    token = uuid4().hex
    moment = observed_at()
    conditions = [WorkJob.id == job.id, WorkJob.username == job.username, WorkJob.cancel_requested == 0,
                  or_(WorkJob.runner_token.is_(None), WorkJob.runner_lease_expires_at <= moment),
                  mission_allows_execution()]
    conditions.append(WorkJob.status.in_(tuple(states)) if states else WorkJob.status.notin_(tuple(TERMINAL)))
    with db.no_autoflush:
        claimed = db.execute(update(WorkJob).where(*conditions).values(
            runner_token=token, runner_generation=WorkJob.runner_generation + 1,
            runner_lease_expires_at=moment + timedelta(seconds=LEASE_SECONDS),
        ).execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "This Run has an active worker or its state changed. Refresh the Run.")
    db.commit()
    db.refresh(job)
    return token


def assert_owned(db: Session, job: WorkJob, token: str | None, *, states: set[str] | None = None) -> None:
    if not token:
        raise RunnerLeaseLost("Work worker has no lease token.")
    moment = observed_at()
    # Foreground activity renews by the same token CAS as the heartbeat. An
    # expired lease permits takeover; it does not prevent its still-current
    # worker from winning renewal first. If takeover won, the changed token
    # fences this write. This avoids self-expiry when heartbeat scheduling or
    # database contention delayed renewal, without weakening takeover fencing.
    conditions = [WorkJob.id == job.id, WorkJob.username == job.username,
                  WorkJob.runner_token == token, WorkJob.cancel_requested == 0,
                  mission_allows_execution()]
    conditions.append(WorkJob.status.in_(tuple(states)) if states else WorkJob.status.notin_(tuple(TERMINAL)))
    with db.no_autoflush:
        claimed = db.execute(update(WorkJob).where(*conditions).values(
            runner_lease_expires_at=moment + timedelta(seconds=LEASE_SECONDS),
        ).execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        db.rollback()
        raise RunnerLeaseLost("Work worker lease was lost or expired.")


def renew(bind, job_id: str, token: str, stop: threading.Event) -> None:
    while not stop.wait(LEASE_RENEW_SECONDS):
        with Session(bind=bind) as db:
            try:
                moment = observed_at()
                renewed = db.execute(update(WorkJob).where(
                    WorkJob.id == job_id, WorkJob.runner_token == token,
                    WorkJob.status.notin_(tuple(TERMINAL)),
                ).values(runner_lease_expires_at=moment + timedelta(seconds=LEASE_SECONDS))
                    .execution_options(synchronize_session=False))
                db.commit()
                if renewed.rowcount != 1:
                    return
            except Exception:
                db.rollback()  # Foreground writes remain fenced by assert_owned.


def release(db: Session, job_id: str, token: str) -> None:
    db.rollback()
    db.execute(update(WorkJob).where(WorkJob.id == job_id, WorkJob.runner_token == token)
               .values(runner_token=None, runner_lease_expires_at=None)
               .execution_options(synchronize_session=False))
    db.commit()
