from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agent.engine import run_agent_task
from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import AgentEvent, AgentTask, AgentTaskStatus, User
from app.schemas import AgentEventOut, AgentTaskCreate, AgentTaskOut, ApprovalRequest
from app.services.checkpoints import list_checkpoints, restore_checkpoint
from app.services.entitlements import limits_for
from app.services.sandbox import sandbox_status

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.get("/sandbox")
def get_sandbox() -> dict:
    return sandbox_status()


@router.post("/tasks", response_model=AgentTaskOut)
async def create_task(
    body: AgentTaskCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AgentTask:
    owned_project(db, user, body.project_id)
    since = datetime.now(timezone.utc) - timedelta(days=1)
    day_count = (
        db.query(AgentTask)
        .filter(AgentTask.user_id == user.id, AgentTask.created_at >= since)
        .count()
    )
    if day_count >= limits_for(user)["agent_tasks_day"]:
        raise HTTPException(status_code=403, detail="Daily agent task limit reached for plan")

    task = AgentTask(
        user_id=user.id,
        project_id=body.project_id,
        surface=body.surface,
        goal=body.goal,
        model_id=body.model_id,
        context=body.context or {},
        status=AgentTaskStatus.queued,
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    # Run inline for simplicity; worker can also pick queued tasks.
    await run_agent_task(db, task.id, approve_dangerous=body.approve_dangerous)
    db.refresh(task)
    return task


@router.get("/tasks", response_model=list[AgentTaskOut])
def list_tasks(
    project_id: uuid.UUID | None = None,
    surface: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AgentTask]:
    q = db.query(AgentTask).filter(AgentTask.user_id == user.id)
    if project_id:
        owned_project(db, user, project_id)
        q = q.filter(AgentTask.project_id == project_id)
    if surface:
        q = q.filter(AgentTask.surface == surface)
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


@router.post("/tasks/{task_id}/cancel", response_model=AgentTaskOut)
def cancel_task(
    task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> AgentTask:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    task.cancel_requested = True
    if task.status in {AgentTaskStatus.queued, AgentTaskStatus.awaiting_approval}:
        task.status = AgentTaskStatus.cancelled
    db.commit()
    db.refresh(task)
    return task


@router.post("/tasks/{task_id}/approve", response_model=AgentTaskOut)
async def approve_task(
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
        db.commit()
        db.refresh(task)
        return task
    pending = (task.result or {}).get("pending_command")
    if pending:
        # Resume by appending an approved tool instruction into context and re-running.
        task.context = {**(task.context or {}), "approved_command": pending, "approval_note": body.note}
        task.status = AgentTaskStatus.queued
        db.commit()
        await run_agent_task(db, task.id, approve_dangerous=True)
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
