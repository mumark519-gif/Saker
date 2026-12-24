from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import SessionLocal, get_db
from app.deps import get_current_user, owned_project
from app.models import AgentEvent, AgentTask, AgentTaskStatus, User
from app.schemas import AgentEventOut, AgentTaskCreate, AgentTaskOut, ApprovalRequest
from app.services.artifacts import task_artifact_dir
from app.services import files as file_service
from app.services.checkpoints import accept_checkpoint, list_checkpoints, restore_checkpoint, save_file_checkpoint
from app.services.diffing import apply_hunk_action, list_change_hunks, unified_diff
from app.services.entitlements import limits_for
from app.services.hooks import load_hooks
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
        # A safety cap against runaway scripts; normal use is governed by the 5-hour and weekly limits.
        raise HTTPException(status_code=429, detail="You've started a lot of agent tasks today. Try again tomorrow, "
                                                     "or contact support if you need more.")
    from app.services.credits import require_usage

    try:
        require_usage(db, user, body.model_id)
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    try:
        assert_can_enqueue(db, user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    context = dict(body.context or {})
    if context.get("effort") not in {"low", "medium", "high", "max"}:
        context.pop("effort", None)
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


@router.get("/tasks/{task_id}/events/stream")
async def task_events_stream(
    task_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """SSE of new agent events. Polls DB; closes when task reaches a terminal status."""
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    user_id = user.id
    db.close()  # a run can take many minutes: give this connection back instead of holding it the whole time

    async def gen():
        last_count = 0
        terminal = {
            AgentTaskStatus.completed.value,
            AgentTaskStatus.failed.value,
            AgentTaskStatus.cancelled.value,
        }
        # Pause points also close the stream so clients can prompt for approval
        stream_end = terminal | {AgentTaskStatus.awaiting_approval.value}
        for _ in range(1500):  # ~10 minutes at 0.4s
            with SessionLocal() as sdb:
                t = sdb.get(AgentTask, task_id)
                if not t or t.user_id != user_id:
                    yield f"data: {json.dumps({'type': 'error', 'message': 'task gone'})}\n\n"
                    return
                events = (
                    sdb.query(AgentEvent)
                    .filter(AgentEvent.task_id == task_id)
                    .order_by(AgentEvent.created_at.asc(), AgentEvent.id)
                    .offset(last_count)
                    .all()
                )
                if events:
                    for ev in events:
                        yield f"data: {json.dumps({'type': 'event', 'id': str(ev.id), 'kind': ev.kind, 'payload': ev.payload or {}, 'created_at': ev.created_at.isoformat() if ev.created_at else None})}\n\n"
                    last_count += len(events)
                yield f"data: {json.dumps({'type': 'status', 'status': t.status.value if hasattr(t.status, 'value') else str(t.status)})}\n\n"
                status_val = t.status.value if hasattr(t.status, "value") else str(t.status)
                # Emit done even when the task finished with zero events (empty success / early fail)
                if status_val in stream_end:
                    yield f"data: {json.dumps({'type': 'done', 'status': status_val})}\n\n"
                    return
            await asyncio.sleep(0.4)

        yield f"data: {json.dumps({'type': 'done', 'status': 'timeout'})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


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


class SteerBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/tasks/{task_id}/steer")
def steer_task(
    task_id: uuid.UUID, body: SteerBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    """Send the working agent a correction or extra detail. It reads it before its next step."""
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status not in {AgentTaskStatus.queued, AgentTaskStatus.planning, AgentTaskStatus.running, AgentTaskStatus.awaiting_approval}:
        raise HTTPException(status_code=409, detail="This task has finished. Send a new message instead.")
    db.add(AgentEvent(task_id=task.id, kind="steer", payload={"text": body.text.strip(), "consumed": False}))
    db.commit()
    return {"ok": True}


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
    # Best-effort: tear down fleet sandboxes for this workspace so cancelled work cannot continue.
    try:
        from app.services.sandbox_fleet import kill_containers_for_task_workspace

        kill_containers_for_task_workspace(task.project_id)
    except Exception:  # noqa: BLE001
        pass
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
    pending_app = (task.result or {}).get("pending_app")
    if isinstance(pending_app, dict) and pending_app.get("name"):
        # An app action: approve exactly this call, once. Other changes still ask.
        task.context = {**(task.context or {}), "approved_app": {"name": pending_app["name"], "args": pending_app.get("args") or {}},
                        "approval_note": body.note}
        enqueue_task(db, task)
    elif pending:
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


class CheckpointRestoreBody(BaseModel):
    path: str | None = None


@router.post("/projects/{project_id}/checkpoints/{task_id}/restore")
def restore(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    body: CheckpointRestoreBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    try:
        return restore_checkpoint(project_id, task_id, path=(body.path if body else None))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class CheckpointAcceptBody(BaseModel):
    path: str | None = None


@router.post("/projects/{project_id}/checkpoints/{task_id}/accept")
def accept(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    body: CheckpointAcceptBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Durable Keep — drop pre-edit snapshots so Reject cannot undo accepted paths."""
    owned_project(db, user, project_id)
    try:
        return accept_checkpoint(project_id, task_id, path=(body.path if body else None))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class HunkBody(BaseModel):
    path: str
    before: str
    after: str
    hunk_index: int
    action: str  # keep | reject
    checkpoint_task_id: str | None = None


@router.post("/projects/{project_id}/hunks")
def apply_hunk(
    project_id: uuid.UUID,
    body: HunkBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Hunk-level Keep/Reject against before/after snapshots."""
    owned_project(db, user, project_id)
    try:
        merged, new_before = apply_hunk_action(body.before, body.after, body.hunk_index, body.action)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    file_service.write_file(project_id, body.path, merged)
    remaining = list_change_hunks(new_before, merged)
    # Refresh checkpoint snapshot to the new baseline when rejecting into a mid state
    if body.checkpoint_task_id and body.action.lower() == "keep" and not remaining:
        try:
            accept_checkpoint(project_id, uuid.UUID(body.checkpoint_task_id), path=body.path)
        except (FileNotFoundError, ValueError):
            pass
    elif body.checkpoint_task_id and body.action.lower() == "reject":
        try:
            # Snapshot current (post-reject) so further Rejects remain consistent
            save_file_checkpoint(project_id, uuid.UUID(body.checkpoint_task_id), body.path, new_before)
        except ValueError:
            pass
    return {
        "path": body.path,
        "action": body.action,
        "hunk_index": body.hunk_index,
        "content": merged,
        "before": new_before,
        "diff": unified_diff(body.path, new_before, merged),
        "remaining_hunks": remaining,
    }


@router.get("/projects/{project_id}/hooks")
def project_hooks(
    project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    owned_project(db, user, project_id)
    return load_hooks(project_id)
