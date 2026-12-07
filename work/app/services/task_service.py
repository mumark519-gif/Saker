from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Mapping
from uuid import uuid4

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.agents.falcon_orchestrator import orchestrator
from app.database import SessionLocal
from app.enterprise.billing.service import require_feature
from app.intelligence.own_module import AgentToolPermissionError, falcon_own_module
from app.models import AgentDefinition, AgentTask, AgentTaskEvent, DocumentFile, Project

_logger = logging.getLogger(__name__)


class TaskCancelled(RuntimeError):
    """Raised cooperatively when a running task is cancelled."""


class TaskExecutionAccessDenied(RuntimeError):
    """Safe execution denial, independent of provider exceptions."""


def _require_execution_access(db: Session, task: AgentTask) -> None:
    feature = "agents" if isinstance((task.input_json or {}).get("agent_definition"), Mapping) else "work"
    from app.services.work_usage import require_task_available

    try:
        require_feature(db, task.username, feature)
        require_task_available(db, task.username)  # the shared 5-hour and weekly limits
    except PermissionError as exc:
        raise TaskExecutionAccessDenied(str(exc)) from exc
    if task.project_id and db.query(Project).populate_existing().filter_by(
        id=task.project_id, username=task.username,
    ).first() is None:
        raise TaskExecutionAccessDenied("Task execution requires an owned project that is still available.")
    snapshot = (task.input_json or {}).get("agent_definition")
    if isinstance(snapshot, Mapping):
        definition = db.query(AgentDefinition).populate_existing().filter_by(
            id=snapshot.get("id"), username=task.username,
        ).first()
        if definition is None or not definition.enabled:
            raise TaskExecutionAccessDenied("Task execution requires an owned agent that is still enabled.")
        # Keep admission instructions immutable, but never retain revoked grants.
        if not set(snapshot.get("tools") or []).issubset(set(definition.tools_json or [])):
            raise TaskExecutionAccessDenied("Task execution requires agent tool permissions that are still granted.")
        knowledge = set(snapshot.get("knowledge_document_ids") or [])
        if not knowledge.issubset(set(definition.knowledge_json or [])):
            raise TaskExecutionAccessDenied("Task execution requires knowledge permissions that are still granted.")
        if knowledge and db.query(DocumentFile).filter(
            DocumentFile.id.in_(knowledge), DocumentFile.username == task.username,
        ).count() != len(knowledge):
            raise TaskExecutionAccessDenied("Task execution requires owned knowledge documents that are still available.")


def _deny_ready_execution(db: Session, task: AgentTask, error: TaskExecutionAccessDenied) -> None:
    stopped = now()
    changed = db.query(AgentTask).filter(
        AgentTask.id == task.id, AgentTask.username == task.username,
        AgentTask.status.in_(("queued", "awaiting_approval")),
        (AgentTask.approval_required == 0) | (AgentTask.approved == 1),
    ).update({"status": "failed", "error": str(error), "finished_at": stopped,
              "updated_at": stopped}, synchronize_session=False)
    if changed:
        event(db, task, "execution_denied", "Worker denied execution before provider or tool use.", {"error": str(error)})
    db.commit()
    db.refresh(task)


def now() -> datetime:
    return datetime.now(timezone.utc)


def event(
    db: Session,
    task: AgentTask,
    kind: str,
    message: str,
    payload: Mapping[str, Any] | None = None,
) -> None:
    db.add(
        AgentTaskEvent(
            task_id=task.id,
            username=task.username,
            event_type=kind,
            message=message,
            payload=dict(payload or {}),
            created_at=now(),
        )
    )


def enqueue(
    db: Session,
    username: str,
    goal: str,
    project_id: str | None = None,
    approval_required: bool = False,
    input_data: Mapping[str, Any] | None = None,
) -> AgentTask:
    """Enqueue a legacy AgentTask for retained workers/tests only.

    New product admissions must use ``task_work.admit`` → canonical Work jobs
    so job IDs, permissions, progress, and lifecycle stay on one engine.
    """
    task = AgentTask(
        id=uuid4().hex,
        username=username,
        project_id=project_id,
        goal=goal.strip(),
        status="awaiting_approval" if approval_required else "queued",
        approval_required=int(approval_required),
        input_json=dict(input_data or {}),
        created_at=now(),
        updated_at=now(),
    )
    db.add(task)
    event(db, task, "created", "Task created.")
    db.commit()
    db.refresh(task)
    return task


def run_task(db: Session, task: AgentTask) -> AgentTask:
    db.refresh(task)
    if task.status not in {"queued", "awaiting_approval"}:
        return task
    if task.retry_after and task.retry_after.replace(tzinfo=timezone.utc) > now():
        return task
    if task.approval_required and not task.approved:
        changed = (
            db.query(AgentTask)
            .filter(
                AgentTask.id == task.id,
                AgentTask.status == "queued",
                AgentTask.approval_required == 1,
                AgentTask.approved == 0,
            )
            .update({"status": "awaiting_approval", "updated_at": now()}, synchronize_session=False)
        )
        if changed:
            event(db, task, "approval_required", "Task is waiting for human approval.")
        db.commit()
        db.refresh(task)
        return task
    started = now()
    try:
        _require_execution_access(db, task)
    except TaskExecutionAccessDenied as exc:
        _deny_ready_execution(db, task, exc)
        return task
    claimed = (
        db.query(AgentTask)
        .filter(
            AgentTask.id == task.id,
            AgentTask.status.in_(("queued", "awaiting_approval")),
            or_(AgentTask.retry_after.is_(None), AgentTask.retry_after <= now()),
            (AgentTask.approval_required == 0) | (AgentTask.approved == 1),
        )
        .update({"status": "running", "started_at": started, "updated_at": started, "retry_after": None}, synchronize_session=False)
    )
    if not claimed:
        db.rollback()
        db.refresh(task)
        return task
    db.refresh(task)
    event(db, task, "started", "Task execution started.")
    db.commit()
    return _execute_and_finalize(db, task)


def claim_next(db: Session, username: str | None = None) -> AgentTask | None:
    query = (
        db.query(AgentTask)
        .filter(AgentTask.status == "queued", (AgentTask.approval_required == 0) | (AgentTask.approved == 1),
                or_(AgentTask.retry_after.is_(None), AgentTask.retry_after <= now()))
        .order_by(AgentTask.priority.desc(), AgentTask.created_at.asc())
    )
    if username:
        query = query.filter(AgentTask.username == username)
    task = query.with_for_update(skip_locked=True).first()
    if not task:
        return None
    try:
        _require_execution_access(db, task)
    except TaskExecutionAccessDenied as exc:
        _deny_ready_execution(db, task, exc)
        return None
    started = now()
    claimed = (
        db.query(AgentTask)
        .filter(
            AgentTask.id == task.id,
            AgentTask.status == "queued",
            or_(AgentTask.retry_after.is_(None), AgentTask.retry_after <= now()),
            (AgentTask.approval_required == 0) | (AgentTask.approved == 1),
        )
        .update({"status": "running", "started_at": started, "updated_at": started, "retry_after": None}, synchronize_session=False)
    )
    if not claimed:
        db.rollback()
        return None
    db.refresh(task)
    event(db, task, "started", "Task claimed by a Saker worker.")
    db.commit()
    db.refresh(task)
    return task


def process_next(db: Session, username: str | None = None) -> AgentTask | None:
    task = claim_next(db, username)
    if not task:
        return None
    return _execute_and_finalize(db, task)


def _heartbeat_once(task_id: str) -> bool:
    """Refresh a live run's lease using a session owned by this thread."""
    with SessionLocal() as heartbeat_db:
        changed = (
            heartbeat_db.query(AgentTask)
            .filter(AgentTask.id == task_id, AgentTask.status == "running")
            .update({"updated_at": now()}, synchronize_session=False)
        )
        heartbeat_db.commit()
        return bool(changed)


def _execute_and_finalize(db: Session, task: AgentTask) -> AgentTask:
    try:
        _require_execution_access(db, task)
        result = _execute_task(db, task)
        _require_execution_access(db, task)
        if isinstance(result, Mapping) and str(result.get("status", "")).lower() in {
            "error",
            "failed",
        }:
            raise RuntimeError(str(result.get("error") or result.get("message") or "Workflow returned a failure."))
        finished = now()
        changed = (
            db.query(AgentTask)
            .filter(
                AgentTask.id == task.id,
                AgentTask.status == "running",
            )
            .update(
                {
                    "output_json": result,
                    "error": None,
                    "status": "completed",
                    "finished_at": finished,
                    "updated_at": finished,
                },
                synchronize_session=False,
            )
        )
        if changed:
            event(
                db,
                task,
                "completed",
                "Task completed and returned a result.",
                {"status": result.get("status") if isinstance(result, Mapping) else None},
            )
    except TaskExecutionAccessDenied as exc:
        db.rollback()
        _record_failure(db, task, str(exc))
    except TaskCancelled:
        db.rollback()
        db.refresh(task)
        if task.status == "running":
            task.status = "cancelled"
            task.finished_at = now()
            task.updated_at = now()
            event(db, task, "cancelled", "Task execution stopped after cancellation.")
    except AgentToolPermissionError:
        db.rollback()
        _record_failure(db, task, "Agent plan requested an unauthorized tool. Review the agent's tool permissions and create a new run.")
    except Exception as exc:
        # Provider/HTTP/tool exceptions may embed credentials or private content.
        # Roll back a failed DB transaction before recording a safe error summary.
        db.rollback()
        safe_error = f"Task execution failed ({type(exc).__name__}). Check the configured providers and tools before retrying."
        _record_failure(db, task, safe_error)
    db.commit()
    db.refresh(task)
    return task


def _record_failure(db: Session, task: AgentTask, safe_error: str) -> None:
    finished = now()
    changed = (
        db.query(AgentTask)
        .filter(AgentTask.id == task.id, AgentTask.status == "running")
        .update({"status": "failed", "error": safe_error, "finished_at": finished,
                 "updated_at": finished}, synchronize_session=False)
    )
    if changed:
        event(db, task, "failed", "Task execution failed.", {"error": safe_error})


def _execute_task(db: Session, task: AgentTask) -> Any:
    inputs = dict(task.input_json or {})
    definition = inputs.get("agent_definition")
    if isinstance(definition, Mapping):
        from app.services.skill_service import discover_enabled_skills

        context = dict(inputs.get("context") or {})
        # Refresh discovery at execution, not enqueue: queued tasks must not
        # retain disabled capabilities or trust client-supplied installations.
        context["available_skills"] = discover_enabled_skills(db, task.username)
        context["agent"] = {
            "id": definition.get("id"),
            "name": definition.get("name"),
            "instructions": definition.get("instructions"),
            "model_mode": definition.get("model_mode"),
            "allowed_tools": list(definition.get("tools") or []),
            "knowledge_document_ids": list(definition.get("knowledge_document_ids") or []),
        }
        event(
            db,
            task,
            "agent_configured",
            "Saved agent instructions, model policy, tools and knowledge were attached.",
            {"agent_id": definition.get("id"), "agent_name": definition.get("name")},
        )
        db.commit()
        return falcon_own_module.run(
            task.goal,
            username=task.username,
            instructions=str(definition.get("instructions") or ""),
            allowed_tools=tuple(definition.get("tools") or ()),
            knowledge_document_ids=tuple(definition.get("knowledge_document_ids") or ()),
            context=context,
        )
    return orchestrator.answer(task.goal, {"username": task.username, "user_context": inputs})
