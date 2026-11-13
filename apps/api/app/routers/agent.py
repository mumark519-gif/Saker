from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import AgentEvent, AgentTask, AgentTaskStatus, User
from app.schemas import AgentEventOut, AgentTaskCreate, AgentTaskOut, ApprovalRequest
from app.services.artifacts import task_artifact_dir
from app.services.checkpoints import list_checkpoints, restore_checkpoint
from app.services.entitlements import limits_for
from app.services.queue import (
    ACTIVE_STATUSES,
    assert_can_enqueue,
    enqueue_task,
    request_pause,
    resume_task,
)
from app.services.sandbox import sandbox_status

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.get("/sandbox")
def get_sandbox() -> dict:
    return sandbox_status()


@router.get("/cloud")
def cloud_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    limits = limits_for(user)
    active = (
        db.query(AgentTask)
        .filter(AgentTask.user_id == user.id, AgentTask.status.in_(tuple(ACTIVE_STATUSES)))
        .count()
    )
    running = (
        db.query(AgentTask)
        .filter(
            AgentTask.user_id == user.id,
            AgentTask.status.in_(
                (AgentTaskStatus.planning, AgentTaskStatus.running, AgentTaskStatus.awaiting_approval)
            ),
        )
        .count()
    )
    return {
        "cloud_execution": True,
        "browser_independent": True,
        "active_tasks": active,
        "running_tasks": running,
        "concurrent_limit": limits["concurrent_tasks"],
        "max_execution_seconds": limits["max_execution_seconds"],
        "queue": "postgres_leases",
        "note": "Tasks persist in DB and are processed by background workers. Closing the browser does not stop them.",
    }


@router.post("/tasks", response_model=AgentTaskOut)
def create_task(
    body: AgentTaskCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AgentTask:
    """Enqueue a cloud task. Does not wait for completion (browser-independent)."""
    owned_project(db, user, body.project_id)
    since = datetime.now(timezone.utc) - timedelta(days=1)
    day_count = (
        db.query(AgentTask)
        .filter(AgentTask.user_id == user.id, AgentTask.created_at >= since)
        .count()
    )
    if day_count >= limits_for(user)["agent_tasks_day"]:
        raise HTTPException(status_code=403, detail="Daily agent task limit reached for plan")
    try:
        assert_can_enqueue(db, user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    context = dict(body.context or {})
    if body.approve_dangerous:
        context["approve_dangerous"] = True

    task = AgentTask(
        user_id=user.id,
        project_id=body.project_id,
        surface=body.surface,
        goal=body.goal,
        model_id=body.model_id,
        context=context,
        status=AgentTaskStatus.queued,
        cloud=True,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    enqueue_task(db, task)
    db.refresh(task)
    return task


@router.get("/tasks", response_model=list[AgentTaskOut])
def list_tasks(
    project_id: uuid.UUID | None = None,
    surface: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AgentTask]:
    q = db.query(AgentTask).filter(AgentTask.user_id == user.id)
    if project_id:
        owned_project(db, user, project_id)
        q = q.filter(AgentTask.project_id == project_id)
    if surface:
        q = q.filter(AgentTask.surface == surface)
    if status:
        q = q.filter(AgentTask.status == status)
    return q.order_by(AgentTask.created_at.desc()).limit(100).all()


@router.get("/tasks/{task_id}", response_model=AgentTaskOut)
def get_task(task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> AgentTask:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.get("/tasks/{task_id}/events", response_model=list[AgentEventOut])
def task_events(
    task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[AgentEvent]:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    return (
        db.query(AgentEvent)
        .filter(AgentEvent.task_id == task_id)
        .order_by(AgentEvent.created_at.asc())
        .all()
    )


@router.get("/tasks/{task_id}/artifacts")
def task_artifacts(
    task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    root = task_artifact_dir(task_id)
    files = [p.name for p in root.iterdir() if p.is_file()] if root.exists() else []
    return {"task_id": str(task_id), "files": files, "path": str(root)}


@router.post("/tasks/{task_id}/cancel", response_model=AgentTaskOut)
def cancel_task(
    task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> AgentTask:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    task.cancel_requested = True
    if task.status in {
        AgentTaskStatus.queued,
        AgentTaskStatus.awaiting_approval,
        AgentTaskStatus.paused,
    }:
        task.status = AgentTaskStatus.cancelled
        task.finished_at = datetime.now(timezone.utc)
        task.worker_id = None
        task.lease_owner = None
        task.lease_expires_at = None
    db.commit()
    db.refresh(task)
    return task


@router.post("/tasks/{task_id}/pause", response_model=AgentTaskOut)
def pause_task(
    task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> AgentTask:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    try:
        return request_pause(db, task)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/resume", response_model=AgentTaskOut)
def resume_task_endpoint(
    task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> AgentTask:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    try:
        assert_can_enqueue(db, user)
        return resume_task(db, task)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/approve", response_model=AgentTaskOut)
def approve_task(
    task_id: uuid.UUID,
    body: ApprovalRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AgentTask:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != AgentTaskStatus.awaiting_approval:
        raise HTTPException(status_code=400, detail="Task is not awaiting approval")
    if not body.approved:
        task.status = AgentTaskStatus.cancelled
        task.error = body.note or "User rejected dangerous command"
        task.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(task)
        return task
    pending = (task.result or {}).get("pending_command")
    if pending:
        task.context = {
            **(task.context or {}),
            "approved_command": pending,
            "approval_note": body.note,
            "approve_dangerous": True,
        }
        enqueue_task(db, task)
    db.refresh(task)
    return task


@router.get("/projects/{project_id}/checkpoints")
def checkpoints(
    project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    owned_project(db, user, project_id)
    return {"checkpoints": list_checkpoints(project_id)}


@router.post("/projects/{project_id}/checkpoints/{task_id}/restore")
def restore(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    try:
        return restore_checkpoint(project_id, task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
