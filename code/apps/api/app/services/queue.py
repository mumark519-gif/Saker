from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import AgentEvent, AgentTask, AgentTaskStatus, User
from app.services.entitlements import limits_for

ACTIVE_STATUSES = {
    AgentTaskStatus.queued,
    AgentTaskStatus.planning,
    AgentTaskStatus.running,
    AgentTaskStatus.awaiting_approval,
    AgentTaskStatus.paused,
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def emit(db: Session, task: AgentTask, kind: str, payload: dict) -> None:
    db.add(AgentEvent(task_id=task.id, kind=kind, payload=payload))
    db.commit()


def count_active_tasks(db: Session, user_id: uuid.UUID) -> int:
    return (
        db.query(AgentTask)
        .filter(AgentTask.user_id == user_id, AgentTask.status.in_(tuple(ACTIVE_STATUSES)))
        .count()
    )


def assert_can_enqueue(db: Session, user: User) -> None:
    limits = limits_for(user)
    concurrent = limits.get("concurrent_tasks", 1)
    active = count_active_tasks(db, user.id)
    if active >= concurrent:
        raise PermissionError(f"Concurrent task limit reached ({concurrent})")


def enqueue_task(db: Session, task: AgentTask) -> AgentTask:
    task.status = AgentTaskStatus.queued
    task.worker_id = None
    task.lease_owner = None
    task.lease_expires_at = None
    task.pause_requested = False
    db.commit()
    db.refresh(task)
    emit(db, task, "queued", {"cloud": True, "attempt": task.attempt})
    return task


def recover_stale_leases(db: Session, *, max_attempts: int = 3) -> int:
    now = utcnow()
    recovered = 0
    stale = (
        db.query(AgentTask)
        .filter(
            AgentTask.status.in_(
                (AgentTaskStatus.planning, AgentTaskStatus.running, AgentTaskStatus.queued)
            ),
            AgentTask.lease_expires_at.is_not(None),
            AgentTask.lease_expires_at < now,
            AgentTask.cancel_requested.is_(False),
        )
        .all()
    )
    for task in stale:
        if task.attempt >= max_attempts:
            task.status = AgentTaskStatus.failed
            task.error = "Abandoned after max lease recovery attempts"
            task.worker_id = None
            task.lease_owner = None
            task.lease_expires_at = None
            db.commit()
            emit(db, task, "failed", {"error": task.error, "recovery": True})
        else:
            prev = task.worker_id
            task.status = AgentTaskStatus.queued
            task.worker_id = None
            task.lease_owner = None
            task.lease_expires_at = None
            db.commit()
            emit(
                db,
                task,
                "lease_recovered",
                {"previous_worker": prev, "attempt": task.attempt},
            )
            recovered += 1
    return recovered


def claim_next_task(
    db: Session,
    *,
    worker_id: str,
    lease_seconds: int = 60,
) -> AgentTask | None:
    recover_stale_leases(db)
    now = utcnow()
    task = (
        db.query(AgentTask)
        .filter(
            AgentTask.status == AgentTaskStatus.queued,
            AgentTask.cancel_requested.is_(False),
            AgentTask.pause_requested.is_(False),
        )
        .order_by(AgentTask.created_at.asc())
        .first()
    )
    if not task:
        return None

    lease_token = uuid.uuid4().hex
    task.worker_id = worker_id
    task.lease_owner = lease_token
    task.lease_expires_at = now + timedelta(seconds=lease_seconds)
    task.heartbeat_at = now
    task.attempt = int(task.attempt or 0) + 1
    task.started_at = task.started_at or now
    db.commit()
    db.refresh(task)
    emit(
        db,
        task,
        "claimed",
        {"worker_id": worker_id, "attempt": task.attempt, "lease_seconds": lease_seconds},
    )
    return task


def heartbeat(
    db: Session,
    task_id: uuid.UUID,
    *,
    worker_id: str,
    lease_owner: str,
    lease_seconds: int = 60,
) -> bool:
    task = db.get(AgentTask, task_id)
    if not task:
        return False
    if task.worker_id != worker_id or task.lease_owner != lease_owner:
        return False
    if task.cancel_requested or task.pause_requested:
        return False
    now = utcnow()
    task.heartbeat_at = now
    task.lease_expires_at = now + timedelta(seconds=lease_seconds)
    db.commit()
    return True


def release_lease(db: Session, task: AgentTask) -> None:
    task.worker_id = None
    task.lease_owner = None
    task.lease_expires_at = None
    db.commit()


def request_pause(db: Session, task: AgentTask) -> AgentTask:
    if task.status in {
        AgentTaskStatus.completed,
        AgentTaskStatus.failed,
        AgentTaskStatus.cancelled,
    }:
        raise ValueError("Task is already finished")
    task.pause_requested = True
    if task.status == AgentTaskStatus.queued:
        task.status = AgentTaskStatus.paused
        release_lease(db, task)
        emit(db, task, "paused", {"phase": "queued"})
    else:
        db.commit()
        emit(db, task, "pause_requested", {})
    db.refresh(task)
    return task


def resume_task(db: Session, task: AgentTask) -> AgentTask:
    if task.status != AgentTaskStatus.paused and not task.pause_requested:
        raise ValueError("Task is not paused")
    task.pause_requested = False
    task.status = AgentTaskStatus.queued
    task.worker_id = None
    task.lease_owner = None
    task.lease_expires_at = None
    db.commit()
    db.refresh(task)
    emit(db, task, "resumed", {})
    return task


def execution_timed_out(task: AgentTask, limit_seconds: int) -> bool:
    if not task.started_at or limit_seconds <= 0:
        return False
    started = task.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return (utcnow() - started).total_seconds() > limit_seconds
