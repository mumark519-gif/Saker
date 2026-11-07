from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, literal, select, union_all
from sqlalchemy.orm import Session

from app.agents.falcon_orchestrator import orchestrator
from app.auth import get_current_user
from app.database import get_db
from app.enterprise.billing.service import require_feature_http
from app.models import (
    AgentDefinition,
    AgentTask,
    AgentTaskEvent,
    AuditLogRecord,
    DocumentFile,
    Project,
    WorkJob,
    WorkJobEvent,
)
from app.services import task_work

router = APIRouter(prefix="/agents", tags=["agents"])
ALLOWED_TOOLS = frozenset({"web_search", "document_search", "python"})
ALLOWED_MODEL_MODES = frozenset({"auto", "fast", "reasoning"})


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: str = Field(min_length=1, max_length=20_000)
    context: dict | None = None


class DefinitionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    instructions: str = Field(min_length=1, max_length=20_000)
    model_mode: str = "auto"
    tools: list[str] = Field(default_factory=list, max_length=20)
    knowledge_document_ids: list[str] = Field(default_factory=list, max_length=100)
    project_id: str | None = None
    approval_required: bool = False
    enabled: bool = True


class DefinitionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    instructions: str | None = Field(default=None, min_length=1, max_length=20_000)
    model_mode: str | None = None
    tools: list[str] | None = Field(default=None, max_length=20)
    knowledge_document_ids: list[str] | None = Field(default=None, max_length=100)
    project_id: str | None = None
    approval_required: bool | None = None
    enabled: bool | None = None


class DefinitionRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: str = Field(min_length=1, max_length=20_000)
    context: dict = Field(default_factory=dict)


def _owned(db: Session, username: str, definition_id: str) -> AgentDefinition:
    row = db.query(AgentDefinition).filter_by(id=definition_id, username=username).first()
    if not row:
        raise HTTPException(404, "Agent definition not found")
    return row


def _validate_scope(db: Session, username: str, project_id: str | None, tools: list[str], knowledge_ids: list[str]):
    normalized_tools = list(dict.fromkeys(str(tool).strip().lower() for tool in tools))
    if any(tool not in ALLOWED_TOOLS for tool in normalized_tools):
        raise HTTPException(422, "Agent tools must use the supported Falcon tool catalog")
    knowledge = list(dict.fromkeys(str(item).strip() for item in knowledge_ids if str(item).strip()))
    if project_id and not db.query(Project).filter_by(id=project_id, username=username).first():
        raise HTTPException(404, "Project not found")
    if knowledge:
        count = db.query(DocumentFile).filter(DocumentFile.id.in_(knowledge), DocumentFile.username == username).count()
        if count != len(knowledge):
            raise HTTPException(404, "One or more knowledge documents were not found")
    return normalized_tools, knowledge


def _out(row: AgentDefinition) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "instructions": row.instructions,
        "model_mode": row.model_mode,
        "tools": row.tools_json or [],
        "knowledge_document_ids": row.knowledge_json or [],
        "project_id": row.project_id,
        "approval_required": bool(row.approval_required),
        "enabled": bool(row.enabled),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _task_out(task: AgentTask, events: list[AgentTaskEvent] | None = None) -> dict:
    """Read-model for retained AgentTask rows. New agent runs use task_work / Work."""
    from app.services.work_lifecycle import lifecycle_payload

    result = {
        "id": task.id,
        "work_job_id": None,
        "goal": task.goal,
        "status": task.status,
        "project_id": task.project_id,
        "approval_required": bool(task.approval_required),
        "approved": bool(task.approved),
        "output": task.output_json,
        "error": task.error,
        "proof_available": False,
        "created_at": task.created_at,
        "started_at": task.started_at,
        "finished_at": task.finished_at,
        "work_url": None,
        "execution_engine": "legacy_agent_task",
    }
    result.update(lifecycle_payload({
        "status": task.status,
        "artifacts": [],
        "error": task.error,
        "worker_active": False,
        "pause_requested": False,
    }))
    if events is not None:
        result["events"] = [
            {"type": item.event_type, "message": item.message, "payload": item.payload, "created_at": item.created_at}
            for item in events
        ]
    return result


def _audit(db: Session, username: str, event: str, definition_id: str, **details) -> None:
    db.add(AuditLogRecord(username=username, event=event, details={"agent_definition_id": definition_id, **details}))


@router.post("/run")
def run(req: AgentRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    require_feature_http(db, current_user, "agents")
    return orchestrator.answer(req.goal, {"username": current_user, "user_context": req.context})


@router.post("/prepare")
def prepare(req: AgentRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    require_feature_http(db, current_user, "agents")
    return orchestrator.prepare(req.goal, {"username": current_user, "user_context": req.context})


@router.get("/definitions")
def definitions(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(AgentDefinition)
        .filter_by(username=current_user)
        .order_by(AgentDefinition.updated_at.desc())
        .limit(100)
        .all()
    )
    return {"agents": [_out(row) for row in rows]}


@router.post("/definitions", status_code=201)
def create_definition(
    body: DefinitionCreate, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)
):
    if db.query(AgentDefinition).filter_by(username=current_user).count() >= 100:
        raise HTTPException(429, "Agent definition limit reached")
    if body.model_mode not in ALLOWED_MODEL_MODES:
        raise HTTPException(422, "Unsupported agent model mode")
    tools, knowledge = _validate_scope(db, current_user, body.project_id, body.tools, body.knowledge_document_ids)
    row = AgentDefinition(
        id=uuid4().hex,
        username=current_user,
        project_id=body.project_id,
        name=body.name.strip(),
        description=body.description.strip(),
        instructions=body.instructions.strip(),
        model_mode=body.model_mode,
        tools_json=tools,
        knowledge_json=knowledge,
        approval_required=int(body.approval_required),
        enabled=int(body.enabled),
    )
    _audit(db, current_user, "agent.definition.created", row.id, tool_count=len(tools), knowledge_count=len(knowledge))
    db.add(row)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.patch("/definitions/{definition_id}")
def update_definition(
    definition_id: str,
    body: DefinitionUpdate,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, current_user, definition_id)
    values = body.model_dump(exclude_unset=True)
    model_mode = values.get("model_mode", row.model_mode)
    if model_mode not in ALLOWED_MODEL_MODES:
        raise HTTPException(422, "Unsupported agent model mode")
    project_id = values.get("project_id", row.project_id)
    tools, knowledge = _validate_scope(
        db,
        current_user,
        project_id,
        values.get("tools", row.tools_json or []),
        values.get("knowledge_document_ids", row.knowledge_json or []),
    )
    for field in ("name", "description", "instructions"):
        if field in values:
            setattr(row, field, values[field].strip())
    row.project_id = project_id
    row.model_mode = model_mode
    row.tools_json = tools
    row.knowledge_json = knowledge
    if "approval_required" in values:
        row.approval_required = int(values["approval_required"])
    if "enabled" in values:
        row.enabled = int(values["enabled"])
    row.updated_at = datetime.now(timezone.utc)
    _audit(db, current_user, "agent.definition.updated", row.id, tool_count=len(tools), knowledge_count=len(knowledge))
    db.commit()
    db.refresh(row)
    return _out(row)


@router.delete("/definitions/{definition_id}", status_code=204)
def delete_definition(definition_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = _owned(db, current_user, definition_id)
    _audit(db, current_user, "agent.definition.deleted", row.id)
    db.delete(row)
    db.commit()


@router.post("/definitions/{definition_id}/runs", status_code=201)
def run_definition(
    definition_id: str,
    body: DefinitionRun,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, current_user, definition_id)
    if not row.enabled:
        raise HTTPException(409, "This agent is disabled")
    require_feature_http(db, current_user, "agents")
    try:
        job = task_work.admit(db, current_user, SimpleNamespace(
            goal=body.goal, project_id=row.project_id,
            approval_required=bool(row.approval_required), input=body.context,
        ), persist=False, agent_definition_id=row.id)
        _audit(db, current_user, "agent.run.created", row.id, task_id=job.id,
               work_job_id=job.id, approval_required=bool(row.approval_required))
        db.commit()
        db.refresh(job)
    except Exception:
        db.rollback()
        raise
    return task_work.project_task(db, job)


@router.get("/definitions/{definition_id}/runs")
def definition_runs(
    definition_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
):
    _owned(db, current_user, definition_id)
    legacy = (
        db.query(AgentTask)
        .filter(
            AgentTask.username == current_user,
            AgentTask.input_json["agent_definition"]["id"].as_string() == definition_id,
        )
    )
    canonical = task_work.task_jobs(db, current_user).filter(
        WorkJob.plan_json["agent_definition"]["id"].as_string() == definition_id,
    )
    combined = union_all(
        legacy.with_entities(AgentTask.id.label("id"), AgentTask.created_at.label("created_at"),
                             literal("legacy").label("source")).statement,
        canonical.with_entities(WorkJob.id.label("id"), WorkJob.created_at.label("created_at"),
                                literal("work").label("source")).statement,
    ).subquery()
    page = db.execute(select(combined).order_by(
        combined.c.created_at.desc(), combined.c.id.desc(), combined.c.source.desc(),
    ).offset(offset).limit(limit)).all()
    selected = legacy.filter(AgentTask.id.in_([row.id for row in page if row.source == "legacy"])).all()
    jobs = {job.id: job for job in canonical.filter(
        WorkJob.id.in_([row.id for row in page if row.source == "work"]),
    ).all()}
    ranked_events = (
        select(
            AgentTaskEvent.id,
            func.row_number().over(
                partition_by=AgentTaskEvent.task_id, order_by=AgentTaskEvent.id.desc(),
            ).label("position"),
        )
        .where(AgentTaskEvent.task_id.in_([task.id for task in selected]), AgentTaskEvent.username == current_user)
        .subquery()
    )
    event_rows = (
        db.query(AgentTaskEvent)
        .join(ranked_events, ranked_events.c.id == AgentTaskEvent.id)
        .filter(ranked_events.c.position <= 200)
        .order_by(AgentTaskEvent.id)
        .all()
        if selected
        else []
    )
    by_task: dict[str, list[AgentTaskEvent]] = {task.id: [] for task in selected}
    for item in event_rows:
        by_task[item.task_id].append(item)
    by_job = {identifier: [] for identifier in jobs}
    if jobs:
        ranked_work_events = select(
            WorkJobEvent.id, func.row_number().over(
                partition_by=WorkJobEvent.job_id, order_by=WorkJobEvent.id.desc(),
            ).label("position"),
        ).where(WorkJobEvent.job_id.in_(jobs), WorkJobEvent.username == current_user).subquery()
        for item in db.query(WorkJobEvent).join(
            ranked_work_events, ranked_work_events.c.id == WorkJobEvent.id,
        ).filter(ranked_work_events.c.position <= 200).order_by(WorkJobEvent.id).all():
            by_job[item.job_id].append(item)
    tasks = {task.id: task for task in selected}
    return {"runs": [
        task_work.project_task(db, jobs[row.id], detail=True, events=by_job[row.id]) if row.source == "work"
        else _task_out(tasks[row.id], by_task[row.id])
        for row in page if row.id in (jobs if row.source == "work" else tasks)
    ]}
