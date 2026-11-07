from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import literal, select, union_all
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.enterprise.billing.service import require_feature_http
from app.models import AgentTask, AgentTaskEvent, Project, ScheduledTask, WorkJob
from app.services import task_work
from app.services.task_service import event
from app.services.work_core import cancel_job
from app.services.work_lifecycle import lifecycle_payload

router = APIRouter(prefix="/tasks", tags=["tasks"])


class TaskCreate(BaseModel):
    goal: str = Field(min_length=1, max_length=20000)
    project_id: str | None = None
    approval_required: bool = False
    input: dict = Field(default_factory=dict)


class ScheduleCreate(BaseModel):
    goal: str = Field(min_length=1, max_length=20000)
    cron: str = Field(min_length=1, max_length=120)
    project_id: str | None = None


def serialize(t):
    """Read-model for retained AgentTask rows. New admissions use task_work / Work."""
    payload = {
        "id": t.id,
        "work_job_id": None,
        "goal": t.goal,
        "status": t.status,
        "project_id": t.project_id,
        "approval_required": bool(t.approval_required),
        "approved": bool(t.approved),
        "output": t.output_json,
        "error": t.error,
        "proof_available": False,
        "created_at": t.created_at,
        "started_at": t.started_at,
        "finished_at": t.finished_at,
        "work_url": None,
        "execution_engine": "legacy_agent_task",
    }
    payload.update(lifecycle_payload({
        "status": t.status,
        "artifacts": [],
        "error": t.error,
        "worker_active": False,
        "pause_requested": False,
    }))
    return payload


@router.post("")
def create(body: TaskCreate, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    if {"agent_definition", "workflow"}.intersection(body.input):
        raise HTTPException(422, "Use the dedicated Agent or workflow endpoint for specialized tasks.")
    _require_project(db, current_user, body.project_id)
    require_feature_http(db, current_user, "work")
    return task_work.project_task(db, task_work.admit(db, current_user, body))


@router.get("")
def list_tasks(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    canonical = task_work.task_jobs(db, current_user).with_entities(
        WorkJob.id.label("id"), WorkJob.created_at.label("created_at"), literal("work").label("source")
    )
    legacy = (
        db.query(AgentTask)
        .filter_by(username=current_user)
        .with_entities(
            AgentTask.id.label("id"), AgentTask.created_at.label("created_at"), literal("legacy").label("source")
        )
    )
    combined = union_all(canonical.statement, legacy.statement).subquery()
    selected = db.execute(
        select(combined).order_by(combined.c.created_at.desc(), combined.c.id.desc()).offset(offset).limit(limit)
    ).all()
    work_ids = [row.id for row in selected if row.source == "work"]
    legacy_ids = [row.id for row in selected if row.source == "legacy"]
    work = {row.id: row for row in task_work.task_jobs(db, current_user).filter(WorkJob.id.in_(work_ids)).all()}
    old = {
        row.id: row
        for row in db.query(AgentTask).filter(AgentTask.username == current_user, AgentTask.id.in_(legacy_ids)).all()
    }
    return [
        task_work.project_task(db, work[row.id]) if row.source == "work" else serialize(old[row.id])
        for row in selected
        if row.id in (work if row.source == "work" else old)
    ]


@router.get("/{task_id}")
def get_task(task_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = task_work.task_jobs(db, current_user).filter(WorkJob.id == task_id).first()
    if job is not None:
        return task_work.project_task(db, job, detail=True)
    t = db.query(AgentTask).filter(AgentTask.id == task_id, AgentTask.username == current_user).first()
    if not t:
        raise HTTPException(404, "Task not found")
    events = (
        db.query(AgentTaskEvent)
        .filter(AgentTaskEvent.task_id == task_id, AgentTaskEvent.username == current_user)
        .order_by(AgentTaskEvent.id.desc())
        .limit(200)
        .all()
    )
    data = serialize(t)
    data["events"] = [
        {"type": e.event_type, "message": e.message, "payload": e.payload, "created_at": e.created_at}
        for e in reversed(events)
    ]
    return data


@router.post("/{task_id}/approve")
def approve(task_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = task_work.task_jobs(db, current_user).filter(WorkJob.id == task_id).first()
    if job is not None:
        return task_work.project_task(db, task_work.approve_admission(db, job, current_user))
    t = db.query(AgentTask).filter(AgentTask.id == task_id, AgentTask.username == current_user).first()
    if not t:
        raise HTTPException(404, "Task not found")
    if t.status != "awaiting_approval" or not t.approval_required or t.approved:
        raise HTTPException(409, "Only a task awaiting approval can be approved.")
    require_feature_http(db, current_user, "work")
    changed = (
        db.query(AgentTask)
        .filter(
            AgentTask.id == task_id,
            AgentTask.username == current_user,
            AgentTask.status == "awaiting_approval",
            AgentTask.approval_required == 1,
            AgentTask.approved == 0,
        )
        .update(
            {"approved": 1, "status": "queued", "updated_at": datetime.now(timezone.utc)}, synchronize_session=False
        )
    )
    if not changed:
        db.rollback()
        raise HTTPException(409, "Only a task awaiting approval can be approved.")
    event(db, t, "approved", "Task approved by its owner.")
    db.commit()
    db.refresh(t)
    return serialize(t)


@router.post("/{task_id}/cancel")
def cancel(task_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = task_work.task_jobs(db, current_user).filter(WorkJob.id == task_id).first()
    if job is not None:
        return task_work.project_task(db, cancel_job(db, job))
    t = db.query(AgentTask).filter(AgentTask.id == task_id, AgentTask.username == current_user).first()
    if not t:
        raise HTTPException(404, "Task not found")
    stopped = datetime.now(timezone.utc)
    changed = (
        db.query(AgentTask)
        .filter(
            AgentTask.id == task_id,
            AgentTask.username == current_user,
            AgentTask.status.in_(("queued", "awaiting_approval", "running")),
        )
        .update({"status": "cancelled", "finished_at": stopped, "updated_at": stopped}, synchronize_session=False)
    )
    if changed:
        event(db, t, "cancelled", "Task cancelled by its owner.")
    db.commit()
    db.refresh(t)
    return serialize(t)


@router.post("/schedules")
def schedule(body: ScheduleCreate, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_project(db, current_user, body.project_id)
    require_feature_http(db, current_user, "work")
    row = ScheduledTask(
        id=uuid4().hex,
        username=current_user,
        project_id=body.project_id,
        goal=body.goal,
        cron=body.cron,
        enabled=1,
        created_at=datetime.now(timezone.utc),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "goal": row.goal, "cron": row.cron, "enabled": True}


@router.get("/schedules/list")
def schedules(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        {
            "id": s.id,
            "goal": s.goal,
            "cron": s.cron,
            "enabled": bool(s.enabled),
            "next_run_at": s.next_run_at,
            "last_run_at": s.last_run_at,
        }
        for s in db.query(ScheduledTask)
        .filter(ScheduledTask.username == current_user)
        .order_by(ScheduledTask.created_at.desc())
        .all()
    ]


def _require_project(db: Session, username: str, project_id: str | None) -> None:
    if project_id and db.query(Project).filter_by(id=project_id, username=username).first() is None:
        raise HTTPException(404, "Project not found")
