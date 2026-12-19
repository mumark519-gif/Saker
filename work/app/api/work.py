from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session, aliased

from app.auth import get_current_user
from app.core.settings import inline_requests_allowed, settings
from app.database import get_db
from app.enterprise.billing.service import require_feature_http
from app.intelligence.computer_use import Action, computer_use_policy
from app.models import Project, WorkAction, WorkApproval, WorkJob, WorkJobEvent, WorkMission, WorkSession, WorkStep
from app.services import (
    agent_loop,
    code_workspace,
    interactive_browser,
    proof_share,
    work_missions,
    work_overview,
    work_runner,
    work_usage,
)
from app.services.security_service import as_utc, decrypt_secret, encrypt_secret
from app.services.work_browser import fetch, page_dict, submit, validate_form_fields
from app.services.work_core import (
    cancel_job,
    create_job,
    decision_deadline,
    decision_requires_confirmation,
    deny_approval,
    grant_approval,
    pause_job,
    queue_job,
    refresh_decision,
    resume_job,
    run_job,
    serialize_job,
)
from app.services.work_modes import add_guidance, set_mode
from app.services.work_proof import completion_proof_available
from app.services.work_v1_budget import validated_budget

router = APIRouter(prefix="/work", tags=["work"])


def _inline_requests_allowed() -> bool:
    # Production and development requests dispatch to scripts/worker.py.
    # Only trusted tests may opt into deterministic synchronous execution.
    return inline_requests_allowed(settings)


def _require_work_access(db: Session, username: str) -> None:
    require_feature_http(db, username, "work")


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=8, max_length=2000)
    project_id: str | None = None
    runtime_mode: str = Field(default="public_http", pattern="^(public_http|interactive)$")


class ActionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_type: str = Field(pattern="^(navigate|read|submit_form|observe|click|type|select|upload|scroll|press)$")
    url: str | None = Field(default=None, max_length=2000)
    method: str | None = Field(default=None, pattern="^(get|post)$")
    fields: dict[str, str] = Field(default_factory=dict)
    ref: str | None = Field(default=None, max_length=40)
    value: str | None = Field(default=None, max_length=10_000)
    key: str | None = Field(default=None, max_length=40)
    project_file: str | None = Field(default=None, max_length=500)


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=128)
    goal: str = Field(min_length=1, max_length=20_000)
    kind: str = Field(default="general", pattern="^general$")
    mode: str = Field(default="autonomous", pattern="^(autonomous|together)$")
    budget: dict[str, float] | None = None
    # Files and photos attached in the composer; the task searches only these.
    document_ids: list[str] | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=40)
    style: str | None = Field(default=None, pattern="^(normal|concise|explanatory|formal)$")
    research: bool = False  # Research mode for this message: a thorough, cited report
    incognito: bool = False  # a private chat: kept out of history and memory, deleted after a day
    # "agent" runs Saker's autonomous tool loop; "pipeline" the older planned run.
    engine: str = Field(default="pipeline", pattern="^(pipeline|agent)$")
    # The person's device time zone (e.g. "Asia/Karachi"), so Saker knows their local date and time.
    time_zone: str | None = Field(default=None, max_length=64)


class SecureInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict[str, str] | None = Field(default=None, max_length=6)
    note: str | None = Field(default=None, max_length=300)


class AgentDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: bool
    note: str | None = Field(default=None, max_length=500)


class AgentFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry: str = Field(min_length=1, max_length=64)
    rating: str | None = Field(default=None, pattern="^(up|down)$")
    reason: str | None = Field(default=None, pattern="^(harmful|untrue|instructions|other)$")
    comment: str | None = Field(default=None, max_length=2000)


class AgentReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=20_000)
    model: str | None = Field(default=None, max_length=80)
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    mode: str | None = Field(default=None, pattern="^(autonomous|together)$")
    time_zone: str | None = Field(default=None, max_length=64)
    style: str | None = Field(default=None, pattern="^(normal|concise|explanatory|formal)$")
    research: bool = False


class ModeChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: str = Field(pattern="^(autonomous|together)$")


class GuidanceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2_000)


class ApprovalGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope_hash: str = Field(min_length=64, max_length=64, pattern="^[a-f0-9]{64}$")


class ApprovalConfirm(ApprovalGrant):
    confirmation_scope_hash: str | None = Field(default=None, min_length=64, max_length=64,
                                                pattern="^[a-f0-9]{64}$")


class MissionCriterionRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["manual", "run_verified", "deliverable_kind"]
    description: str | None = Field(default=None, max_length=500)
    kind: str | None = Field(default=None, max_length=40)


class MissionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=1, max_length=20_000)
    success_criteria: list[str | MissionCriterionRule] = Field(min_length=1, max_length=20)
    schedule_cron: str | None = Field(default=None, max_length=120)
    max_scheduled_runs: int | None = Field(default=None, ge=1, le=100)
    budget: dict[str, float] | None = None
    run_once_at: datetime | None = None
    deadline_at: datetime | None = None
    # "agent" runs each scheduled task on Saker's autonomous agent; "pipeline" the planned run.
    engine: str = Field(default="pipeline", pattern="^(pipeline|agent)$")
    time_zone: str | None = Field(default=None, max_length=64)


class MissionStateChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern="^(active|paused|cancelled)$")


class MissionScheduleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schedule_cron: str | None = Field(default=None, max_length=120)
    max_scheduled_runs: int | None = Field(default=None, ge=1, le=100)
    expected_updated_at: datetime
    run_once_at: datetime | None = None
    deadline_at: datetime | None = None


class MissionTrigger(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trigger_key: str = Field(min_length=1, max_length=128, pattern="^[A-Za-z0-9._:-]+$")


class MissionWebhookConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_runs: int = Field(ge=1, le=100)


class MissionRunEventConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_job_id: str | None = Field(default=None, min_length=1, max_length=128)


@router.put("/missions/{mission_id}/run-event")
def configure_mission_run_event(mission_id: str, body: MissionRunEventConfig,
                               current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        mission = work_missions.configure_run_event(db, current_user, mission_id, body.source_job_id)
        return work_missions.serialize_mission(db, mission)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/missions", status_code=201)
def create_work_mission(body: MissionCreate, current_user: str = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    if not body.title.strip() or not body.objective.strip():
        raise HTTPException(422, "Mission title, objective, and success criteria must not be blank.")
    try:
        mission = work_missions.create_mission(
            db, current_user, body.project_id, body.title, body.objective,
            [item if isinstance(item, str) else item.model_dump(exclude_none=True)
             for item in body.success_criteria],
            body.schedule_cron, body.max_scheduled_runs, body.budget, run_once_at=body.run_once_at,
            deadline_at=body.deadline_at, engine=body.engine, time_zone=body.time_zone,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(402, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return work_missions.serialize_mission(db, mission)


@router.get("/missions")
def list_work_missions(project_id: str | None = None, current_user: str = Depends(get_current_user),
                       db: Session = Depends(get_db), offset: int = Query(0, ge=0),
                       limit: int = Query(100, ge=1, le=100)):
    query = db.query(WorkMission).join(Project, Project.id == WorkMission.project_id).filter(
        WorkMission.username == current_user, Project.username == current_user,
    )
    if project_id:
        if db.query(Project).filter_by(id=project_id, username=current_user).first() is None:
            raise HTTPException(404, "Project not found")
        query = query.filter(WorkMission.project_id == project_id)
    rows = query.order_by(WorkMission.updated_at.desc(), WorkMission.id.desc()).offset(offset).limit(limit + 1).all()
    return {"missions": [work_missions.serialize_mission(db, row) for row in rows[:limit]],
            "offset": offset, "limit": limit, "has_more": len(rows) > limit}


@router.get("/missions/{mission_id}")
def get_work_mission(mission_id: str, current_user: str = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    try:
        return work_missions.serialize_mission(db, work_missions.owned_mission(db, current_user, mission_id))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.put("/missions/{mission_id}/schedule")
def configure_mission_schedule(mission_id: str, body: MissionScheduleConfig,
                               current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        mission = work_missions.configure_schedule(db, current_user, mission_id, body.schedule_cron,
                                                   body.max_scheduled_runs, body.expected_updated_at,
                                                   run_once_at=body.run_once_at, deadline_at=body.deadline_at,
                                                   update_deadline="deadline_at" in body.model_fields_set)
        return work_missions.serialize_mission(db, mission)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(404, str(exc)) from exc
    except work_missions.MissionScheduleConflict as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc


@router.post("/missions/{mission_id}/state")
def change_work_mission_state(mission_id: str, body: MissionStateChange,
                              current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return work_missions.serialize_mission(
            db, work_missions.set_status(db, current_user, mission_id, body.status),
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/missions/{mission_id}/runs")
def list_work_mission_runs(mission_id: str, offset: int = Query(default=0, ge=0),
                           limit: int = Query(default=25, ge=1, le=100),
                           current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        mission = work_missions.owned_mission(db, current_user, mission_id)
        if db.query(Project).filter_by(id=mission.project_id, username=current_user).first() is None:
            raise LookupError("Project not found")
        return work_missions.run_history_page(db, mission, offset, limit)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/missions/{mission_id}/runs", status_code=201)
def trigger_work_mission(mission_id: str, body: MissionTrigger,
                         current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return serialize_job(db, work_missions.trigger_run(db, current_user, mission_id, body.trigger_key))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/missions/{mission_id}/webhook")
def configure_mission_webhook(mission_id: str, body: MissionWebhookConfig,
                              response: Response, current_user: str = Depends(get_current_user),
                              db: Session = Depends(get_db)):
    try:
        token = work_missions.configure_webhook(db, current_user, mission_id, body.max_runs)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    response.headers["Cache-Control"] = "no-store"
    return {"token": token, "warning": "Copy this token now; only its hash is stored. Reconfiguring rotates it."}


@router.delete("/missions/{mission_id}/webhook", status_code=204)
def revoke_mission_webhook(mission_id: str, current_user: str = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    try:
        work_missions.revoke_webhook(db, current_user, mission_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/mission-hooks/{mission_id}", status_code=202)
def receive_mission_webhook(mission_id: str, request: Request, db: Session = Depends(get_db)):
    token = request.headers.get("x-falcon-webhook-token", "")
    event_id = request.headers.get("x-falcon-event-id", "")
    try:
        job = work_missions.trigger_webhook_run(db, mission_id, token, event_id)
    except LookupError as exc:
        raise HTTPException(404, "Mission Run not found") from exc
    except PermissionError as exc:
        raise HTTPException(401, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"run_id": job.id, "status": job.status}


def _session(db: Session, username: str, session_id: str) -> WorkSession:
    row = db.query(WorkSession).filter_by(id=session_id, username=username).first()
    if not row:
        raise HTTPException(404, "Work session not found")
    return row


def _job(db: Session, username: str, job_id: str) -> WorkJob:
    row = db.query(WorkJob).filter_by(id=job_id, username=username).first()
    if not row:
        raise HTTPException(404, "Work job not found")
    return row


def _step(db: Session, username: str, job_id: str, step_id: str) -> WorkStep:
    row = db.query(WorkStep).filter_by(id=step_id, job_id=job_id, username=username).first()
    if not row:
        raise HTTPException(404, "Work step not found")
    return row


@router.post("/jobs", status_code=201)
def create_work_job(
    body: JobCreate,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        work_usage.require_task_available(db, current_user)
    except PermissionError as exc:
        raise HTTPException(429, str(exc)) from exc
    _require_model_plan(db, current_user, body.model)
    if body.engine == "agent":
        _require_work_access(db, current_user)
        try:
            return serialize_job(db, agent_loop.create(db, current_user, body.project_id, body.goal, mode=body.mode,
                                                       model_choice=body.model, document_ids=body.document_ids,
                                                       time_zone=body.time_zone, style=body.style,
                                                       research=body.research, incognito=body.incognito))
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    try:
        return serialize_job(db, create_job(db, current_user, body.project_id, body.goal,
                                           budget=body.budget, mode=body.mode,
                                           knowledge_document_ids=body.document_ids or None,
                                           model_choice=body.model))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/models")
def work_models(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services.work_models import list_choices, person_plan

    return list_choices(person_plan(db, current_user))


def _require_model_plan(db: Session, username: str, model: str | None) -> None:
    """Claude Fable and GPT Astra are on Max and above: a lower plan gets a plain 403 instead of a task."""
    from app.services.work_models import person_plan, require_plan

    if not model or model == "auto":
        return
    try:
        require_plan(model, person_plan(db, username))
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc


@router.get("/tool-servers")
def work_tool_servers(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """The person's connected MCP tool servers, by name and tool count."""
    from app.services import mcp_bridge

    rows = mcp_bridge.servers(db, current_user)
    return {
        "available": mcp_bridge.enabled(),
        "servers": [{"name": str(row.get("name") or row.get("id") or "Tool server"),
                     "tools": len(row.get("tools") or [])} for row in rows],
    }


@router.get("/usage")
def work_usage_summary(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """This month's verified-task allowance. Unverified tasks are listed but not charged."""
    return {**work_usage.summary(db, current_user), "task_cap": validated_budget()}


@router.get("/jobs")
def list_work_jobs(
    project_id: str | None = None,
    status: str | None = None,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(WorkJob).filter_by(username=current_user)
    if project_id:
        if not db.query(Project).filter_by(id=project_id, username=current_user).first():
            raise HTTPException(404, "Project not found")
        query = query.filter(WorkJob.project_id == project_id)
    if status:
        query = query.filter(WorkJob.status == status)
    rows = query.order_by(WorkJob.updated_at.desc()).limit(150).all()
    # Private chats never show in your history.
    rows = [row for row in rows if not (row.plan_json or {}).get("incognito")][:100]
    return {"jobs": [serialize_job(db, row, detail=False) for row in rows]}


class JobRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)


@router.patch("/jobs/{job_id}")
def rename_work_job(job_id: str, body: JobRename, current_user: str = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    job = _job(db, current_user, job_id)
    job.title = body.title.strip()[:200]
    db.commit()
    return {"id": job.id, "title": job.title}


class JobStar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starred: bool


@router.put("/jobs/{job_id}/star")
def star_work_job(job_id: str, body: JobStar, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Keep a task at the top of the sidebar, like starring a chat in Claude."""
    job = _job(db, current_user, job_id)
    job.starred = body.starred
    db.commit()
    return {"id": job.id, "starred": job.starred}


class JobMove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=64)


@router.put("/jobs/{job_id}/project")
def move_work_job(job_id: str, body: JobMove, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Move a task to another of the person's projects, like "Add to project" on a Claude chat."""
    from app.models import Project

    job = _job(db, current_user, job_id)
    project = db.query(Project).filter(Project.id == body.project_id, Project.username == current_user).first()
    if project is None:
        raise HTTPException(404, "Project not found")
    job.project_id = project.id
    db.commit()
    return {"id": job.id, "project_id": job.project_id}


@router.delete("/jobs/{job_id}")
def delete_work_job(job_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete a task and everything recorded for it. Files it made stay in Artifacts."""
    job = _job(db, current_user, job_id)
    if job.status in {"running", "pending"}:
        raise HTTPException(409, "Stop the task before deleting it.")
    if job.kind == agent_loop.KIND:
        try:
            from app.services import agent_code
            agent_code.stop(agent_loop.state(job))
        except Exception:  # noqa: BLE001 - a sandbox that's already gone is fine
            pass
    db.query(WorkJob).filter(WorkJob.id == job.id).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


class MemoryText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=500)


class MemorySwitch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.get("/memory")
def list_memory(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import agent_memory
    return {"enabled": agent_memory.enabled(db, current_user), "items": agent_memory.items(db, current_user)}


@router.post("/memory")
def add_memory(body: MemoryText, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import agent_memory
    try:
        return agent_memory.add(db, current_user, body.text)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/memory/settings")
def switch_memory(body: MemorySwitch, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import agent_memory
    agent_memory.set_enabled(db, current_user, body.enabled)
    return {"enabled": agent_memory.enabled(db, current_user)}


@router.patch("/memory/{memory_id}")
def edit_memory(memory_id: int, body: MemoryText, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import agent_memory
    try:
        return agent_memory.update(db, current_user, memory_id, body.text)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/memory/{memory_id}")
def delete_memory(memory_id: int, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import agent_memory
    try:
        agent_memory.delete(db, current_user, memory_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}


@router.delete("/memory")
def clear_memory(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import agent_memory
    return {"deleted": agent_memory.clear(db, current_user)}


@router.get("/decisions")
def list_work_decisions(
    project_id: str | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
    current_user: str = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Discover outstanding Run-step reviews independently of recent Run history."""
    if project_id and not db.query(Project).filter_by(id=project_id, username=current_user).first():
        raise HTTPException(404, "Project not found")
    previous = aliased(WorkApproval)
    latest = select(previous.id).where(
        previous.job_id == WorkApproval.job_id, previous.step_id == WorkApproval.step_id,
        previous.username == current_user,
    ).order_by(previous.status.in_(("pending", "granted")).desc(),
               previous.requested_at.desc(), previous.id.desc()).limit(1).correlate(WorkApproval).scalar_subquery()
    query = db.query(WorkApproval, WorkJob, WorkStep).join(
        WorkJob, WorkJob.id == WorkApproval.job_id,
    ).join(WorkStep, WorkStep.id == WorkApproval.step_id).join(Project, Project.id == WorkJob.project_id).filter(
        WorkApproval.username == current_user, WorkJob.username == current_user,
        WorkStep.username == current_user, Project.username == current_user,
        WorkStep.job_id == WorkJob.id, WorkJob.status == "waiting_approval",
        WorkJob.cancel_requested == 0, WorkStep.status == "waiting_approval",
        work_runner.mission_allows_execution(),
        WorkApproval.status.in_(("pending", "expired")), WorkApproval.id == latest,
    )
    if project_id:
        query = query.filter(WorkJob.project_id == project_id)
    rows = query.order_by(WorkApproval.requested_at.asc(), WorkApproval.id.asc()).offset(offset).limit(limit + 1).all()
    return {"decisions": [{
        "job_id": job.id, "project_id": job.project_id, "job_title": job.title or job.goal,
        "step_title": step.title, "capability": step.capability,
        "decision": {
            "id": approval.id, "step_id": step.id, "scope_hash": approval.scope_hash,
            "status": approval.status, "risk_level": approval.risk_level,
            "requested_at": approval.requested_at, "expires_at": decision_deadline(approval),
            "requires_second_confirmation": bool(approval.risk_level >= 3 or decision_requires_confirmation(job, step)),
        },
    } for approval, job, step in rows[:limit]], "offset": offset, "limit": limit,
        "has_more": len(rows) > limit}


@router.get("/proof")
def list_work_proof(
    project_id: str | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
    current_user: str = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Bounded read-side receipt discovery; paging counts inspected candidates."""
    if project_id and not db.query(Project).filter_by(id=project_id, username=current_user).first():
        raise HTTPException(404, "Project not found")
    query = db.query(WorkJob).join(Project, Project.id == WorkJob.project_id).filter(
        WorkJob.username == current_user, Project.username == current_user,
        WorkJob.status == "completed",
    )
    if project_id:
        query = query.filter(WorkJob.project_id == project_id)
    rows = query.order_by(WorkJob.completed_at.desc(), WorkJob.id.desc()).offset(offset).limit(limit + 1).all()
    inspected = rows[:limit]
    receipts = [{
        "job_id": job.id, "project_id": job.project_id, "title": job.title or job.goal,
        "kind": job.kind, "completed_at": job.completed_at,
    } for job in inspected if completion_proof_available(db, job)]
    return {"proof": receipts, "offset": offset, "limit": limit,
            "inspected": len(inspected), "withheld": len(inspected) - len(receipts),
            "has_more": len(rows) > limit}


@router.get("/metrics")
def get_work_metrics(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Honest reliability record: only runs with verified Proof count as done."""
    rows = db.query(WorkJob).filter(WorkJob.username == current_user).order_by(
        WorkJob.created_at.desc()).limit(500).all()
    finished = [job for job in rows if job.status in {"completed", "failed", "cancelled", "blocked"}]
    proven = sum(1 for job in finished if job.status == "completed" and completion_proof_available(db, job))
    claimed = sum(1 for job in finished if job.status == "completed")
    attempted = len([job for job in finished if job.status != "cancelled"])
    return {
        "window": len(rows),
        "finished": len(finished),
        "completed_with_proof": proven,
        "completed_without_proof": claimed - proven,
        "failed_or_blocked": sum(1 for job in finished if job.status in {"failed", "blocked"}),
        "cancelled": sum(1 for job in finished if job.status == "cancelled"),
        "proven_success_rate": round(proven / attempted, 4) if attempted else None,
        "definition": "Proven success rate counts only runs whose Proof passed verification, "
                      "divided by runs that finished without being cancelled.",
    }


class ProjectFileWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=500)
    content: str = Field(max_length=1_000_000)


@router.get("/projects/{project_id}/files")
def list_work_project_files(project_id: str, current_user: str = Depends(get_current_user),
                            db: Session = Depends(get_db)):
    """Files Saker may read, edit or upload while working in this Project."""
    _require_work_access(db, current_user)
    try:
        return code_workspace.tree(db, project_id, current_user)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.put("/projects/{project_id}/files")
def write_work_project_file(project_id: str, body: ProjectFileWrite,
                            current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Add or replace one Project file as an owner-authored, audited revision."""
    _require_work_access(db, current_user)
    try:
        workspace = code_workspace.workspace(db, project_id, current_user)
        existing = {entry["path"] for entry in code_workspace.tree(db, project_id, current_user)["entries"]
                    if entry["type"] == "file"}
        path = code_workspace.validate_path(body.path)
        operation = "edit" if path in existing else "create"
        proposal = code_workspace.create_proposal(
            db, project_id, current_user, f"Owner file: {path}", workspace.revision,
            [{"operation": operation, "path": path, "content": body.content}],
        )
        applied = code_workspace.decide_proposal(
            db, project_id, current_user, proposal["id"], accept=True, expected_revision=workspace.revision,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"path": path, "revision": applied["revision"], "operation": operation}


@router.get("/overview")
def get_work_overview(project_id: str | None = None, attention_offset: int = Query(default=0, ge=0, le=10000),
                      current_user: str = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    try:
        return work_overview.overview(db, current_user, project_id, attention_offset)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/jobs/{job_id}")
def get_work_job(
    job_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return serialize_job(db, _job(db, current_user, job_id))


@router.post("/jobs/{job_id}/run")
def run_work_job(
    job_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _job(db, current_user, job_id)
    _require_work_access(db, current_user)
    if job.status != "pending":
        raise HTTPException(409, f"A {job.status} job cannot be started.")
    if job.kind == agent_loop.KIND:
        # The worker picks it up within a second; tests run it right here.
        return serialize_job(db, agent_loop.run(db, job) if _inline_requests_allowed() else job)
    return serialize_job(db, run_job(db, job) if _inline_requests_allowed() else queue_job(db, job))


@router.post("/jobs/{job_id}/agent/decision")
def decide_agent_action(job_id: str, body: AgentDecision, current_user: str = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    """Approve or decline the action Saker is waiting on."""
    job = _job(db, current_user, job_id)
    _require_work_access(db, current_user)
    if job.kind != agent_loop.KIND:
        raise HTTPException(409, "This task doesn't take approvals this way.")
    try:
        agent_loop.decide(db, job, approve=body.approve, note=body.note)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return serialize_job(db, agent_loop.run(db, job) if _inline_requests_allowed() else job)


@router.post("/jobs/{job_id}/agent/secure-input")
def secure_agent_input(job_id: str, body: SecureInput, current_user: str = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """The person types a password or code for a site. It goes into Saker's browser and is never stored or shown."""
    job = _job(db, current_user, job_id)
    _require_work_access(db, current_user)
    if job.kind != agent_loop.KIND:
        raise HTTPException(409, "This task doesn't take this.")
    if body.values is not None and any(len(v) > 2000 for v in body.values.values()):
        raise HTTPException(422, "That's too long.")
    try:
        agent_loop.secure_input(db, job, values=body.values, note=body.note)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return serialize_job(db, agent_loop.run(db, job) if _inline_requests_allowed() else job)


@router.get("/jobs/{job_id}/agent/browser/{entry_id}.jpg")
def agent_browser_step(job_id: str, entry_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """The screenshot from one browser step of this task."""
    from app.services import agent_browser

    job = _job(db, current_user, job_id)
    path = agent_browser.step_shot(job, entry_id)
    if path is None:
        raise HTTPException(404, "No screenshot for that step.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/jobs/{job_id}/agent/browser.jpg")
def agent_browser_screenshot(job_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """What Saker's browser shows right now on this task."""
    from app.services import agent_browser

    job = _job(db, current_user, job_id)
    path = agent_browser.screenshot_for(job)
    if path is None:
        raise HTTPException(404, "Saker hasn't opened the browser on this task.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/jobs/{job_id}/agent/feedback")
def rate_agent_answer(job_id: str, body: AgentFeedback, current_user: str = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    job = _job(db, current_user, job_id)
    try:
        return {"feedback": agent_loop.feedback(db, job, body.entry, body.rating, body.reason, body.comment)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class AgentRetry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(default=None, max_length=20_000)


@router.post("/jobs/{job_id}/agent/retry")
def retry_agent_answer(job_id: str, body: AgentRetry | None = None, current_user: str = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """Answer the last request again, from scratch (optionally after editing it)."""
    job = _job(db, current_user, job_id)
    _require_work_access(db, current_user)
    try:
        work_usage.require_task_available(db, current_user)
    except PermissionError as exc:
        raise HTTPException(429, str(exc)) from exc
    try:
        agent_loop.retry(db, job, body.text if body else None)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return serialize_job(db, agent_loop.run(db, job) if _inline_requests_allowed() else job)


class AgentVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=0, le=50)


@router.post("/jobs/{job_id}/agent/version")
def show_agent_version(job_id: str, body: AgentVersion, current_user: str = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """Flip the last request between its answers (after an edit or a retry)."""
    job = _job(db, current_user, job_id)
    try:
        agent_loop.show_version(db, job, body.index)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return serialize_job(db, job)


@router.post("/jobs/{job_id}/agent/share")
def share_agent_task(job_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """A read-only link to this conversation. Anyone with it can read it until you turn it off."""
    job = _job(db, current_user, job_id)
    if job.kind != agent_loop.KIND:
        raise HTTPException(409, "Only Saker conversations can be shared this way.")
    token = proof_share.enable(db, job, require_proof=False)
    db.commit()
    return {"token": token}


@router.delete("/jobs/{job_id}/agent/share")
def unshare_agent_task(job_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _job(db, current_user, job_id)
    proof_share.revoke(job)
    db.commit()
    return {"token": None}


@router.get("/shared/{token}")
def shared_agent_task(token: str, db: Session = Depends(get_db)):
    """Public: a conversation someone chose to share."""
    job = proof_share.resolve(db, token, require_proof=False)
    if not job or job.kind != agent_loop.KIND:
        raise HTTPException(404, "This link isn't valid or was turned off.")
    return agent_loop.public_view(job)


@router.post("/jobs/{job_id}/agent/reply")
def reply_to_agent(job_id: str, body: AgentReply, current_user: str = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Answer Saker's question, or continue a finished task."""
    job = _job(db, current_user, job_id)
    _require_work_access(db, current_user)
    if job.kind != agent_loop.KIND:
        raise HTTPException(409, "Start a new task to continue this one.")
    if job.status in {"completed", "failed", "cancelled"}:
        try:
            work_usage.require_task_available(db, current_user)
        except PermissionError as exc:
            raise HTTPException(429, str(exc)) from exc
    _require_model_plan(db, current_user, body.model)
    try:
        from app.services.work_models import validate_choice
        agent_loop.reply(db, job, body.text, model_choice=validate_choice(body.model) if body.model else None,
                         document_ids=body.document_ids, mode=body.mode, time_zone=body.time_zone, style=body.style,
                         research=body.research)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return serialize_job(db, agent_loop.run(db, job) if _inline_requests_allowed() else job)


@router.post("/jobs/{job_id}/resume")
def resume_work_job(
    job_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _job(db, current_user, job_id)
    _require_work_access(db, current_user)
    if job.status in {"completed", "cancelled"}:
        raise HTTPException(409, f"A {job.status} job cannot be resumed.")
    return serialize_job(db, resume_job(db, job, execute=_inline_requests_allowed()))


@router.post("/jobs/{job_id}/pause")
def pause_work_job(job_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _job(db, current_user, job_id)
    return serialize_job(db, pause_job(db, job))


@router.post("/jobs/{job_id}/mode")
def change_work_job_mode(job_id: str, body: ModeChange, current_user: str = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    """Switch between Work for me (autonomous) and Work with me (together), even mid-run."""
    job = _job(db, current_user, job_id)
    _require_work_access(db, current_user)
    # If a worker is mid-step, the new mode applies from the next step boundary.
    try:
        change = set_mode(db, job, body.mode)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    db.refresh(job)
    if change["resume"]:
        job = resume_job(db, job, execute=_inline_requests_allowed())
    return {"change": change, "job": serialize_job(db, job)}


@router.post("/jobs/{job_id}/guidance", status_code=201)
def add_work_job_guidance(job_id: str, body: GuidanceCreate, current_user: str = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    """Steer a running job. Guidance applies to every remaining step."""
    job = _job(db, current_user, job_id)
    _require_work_access(db, current_user)
    try:
        items = add_guidance(db, job, body.text)
    except ValueError as exc:
        raise HTTPException(409 if "cannot" in str(exc) else 422, str(exc)) from exc
    db.commit()
    db.refresh(job)
    return {"guidance": items, "job": serialize_job(db, job)}


class OutcomeResponse(BaseModel):
    accepted: bool
    note: str | None = Field(default=None, max_length=1000)


@router.post("/jobs/{job_id}/outcome")
def respond_to_outcome(job_id: str, body: OutcomeResponse, current_user: str = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """The person accepts the result or says it isn't what they asked for.
    Rejected tasks aren't charged; accepted ones count even if the reviewer found gaps."""
    from app.services import outcome_review

    job = _job(db, current_user, job_id)
    try:
        outcome_review.respond(db, job, body.accepted, body.note)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    db.refresh(job)
    return serialize_job(db, job)


@router.get("/jobs/{job_id}/proof/share")
def get_proof_share(job_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _job(db, current_user, job_id)
    return {"token": proof_share.token_for(job)}


@router.post("/jobs/{job_id}/proof/share")
def share_proof(job_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _job(db, current_user, job_id)
    try:
        token = proof_share.enable(db, job)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"token": token}


@router.delete("/jobs/{job_id}/proof/share")
def unshare_proof(job_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _job(db, current_user, job_id)
    proof_share.revoke(job)
    db.commit()
    return {"token": None}


@router.get("/receipts/{token}")
def public_proof_receipt(token: str, db: Session = Depends(get_db)):
    """Public: anyone with the link can check what was done and that it was verified."""
    job = proof_share.resolve(db, token)
    if not job:
        raise HTTPException(404, "This receipt link is not valid or was turned off.")
    return proof_share.public_receipt(db, job)


@router.get("/jobs/{job_id}/proof")
def get_work_job_proof(job_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _job(db, current_user, job_id)
    if not job.proof_json or not completion_proof_available(db, job):
        raise HTTPException(404, "Proof of Work is not available yet.")
    return job.proof_json


@router.post("/jobs/{job_id}/cancel")
def cancel_work_job(
    job_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _job(db, current_user, job_id)
    if job.status in {"completed", "cancelled"}:
        raise HTTPException(409, f"A {job.status} job cannot be cancelled.")
    if job.kind == agent_loop.KIND:
        return serialize_job(db, agent_loop.cancel(db, job))
    return serialize_job(db, cancel_job(db, job))


@router.post("/jobs/{job_id}/steps/{step_id}/approve")
def approve_work_step(
    job_id: str,
    step_id: str,
    body: ApprovalConfirm,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _job(db, current_user, job_id)
    step = _step(db, current_user, job.id, step_id)
    _require_work_access(db, current_user)
    try:
        approval = grant_approval(db, job, step, current_user, body.scope_hash, body.confirmation_scope_hash)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {
        "id": approval.id,
        "job_id": approval.job_id,
        "step_id": approval.step_id,
        "scope_hash": approval.scope_hash,
        "status": approval.status,
        "decided_at": approval.decided_at,
    }


@router.post("/jobs/{job_id}/steps/{step_id}/refresh-decision")
def refresh_work_decision(
    job_id: str, step_id: str, body: ApprovalGrant,
    current_user: str = Depends(get_current_user), db: Session = Depends(get_db),
):
    job = _job(db, current_user, job_id)
    step = _step(db, current_user, job.id, step_id)
    try:
        return serialize_job(db, refresh_decision(db, job, step, body.scope_hash))
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/jobs/{job_id}/steps/{step_id}/reject")
def reject_work_step(
    job_id: str,
    step_id: str,
    body: ApprovalGrant,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _job(db, current_user, job_id)
    step = _step(db, current_user, job.id, step_id)
    try:
        approval = deny_approval(db, job, step, current_user, body.scope_hash)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {
        "id": approval.id,
        "job_id": approval.job_id,
        "step_id": approval.step_id,
        "scope_hash": approval.scope_hash,
        "status": approval.status,
        "decided_at": approval.decided_at,
    }


@router.get("/jobs/{job_id}/events")
def list_work_job_events(
    job_id: str,
    after_id: int = 0,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _job(db, current_user, job_id)
    rows = (
        db.query(WorkJobEvent)
        .filter(
            WorkJobEvent.job_id == job.id,
            WorkJobEvent.username == current_user,
            WorkJobEvent.id > max(0, after_id),
        )
        .order_by(WorkJobEvent.id)
        .limit(500)
        .all()
    )
    return {"events": [{
        "id": row.id,
        "type": row.event_type,
        "message": row.message,
        "payload": row.payload_json,
        "created_at": row.created_at,
    } for row in rows]}


BROWSER_APPROVAL_WINDOW = timedelta(minutes=30)


def _action_out(row: WorkAction) -> dict:
    stored_payload = row.payload_json or {}
    payload_error = None
    try:
        payload = _public_action_payload(stored_payload)
    except HTTPException as exc:
        payload = {key: value for key, value in stored_payload.items() if key not in {"fields", "fields_encrypted"}}
        payload_error = exc.detail
    return {
        "id": row.id,
        "action_type": row.action_type,
        "status": row.status,
        "target_url": row.target_url,
        "payload": payload,
        "payload_error": payload_error,
        "approval_expires_at": (as_utc(row.created_at) + BROWSER_APPROVAL_WINDOW
                                if row.status in {"awaiting_approval", "expired"} else None),
        "result": row.result_json,
        "error": row.error,
        "created_at": row.created_at,
        "started_at": row.started_at,
        "completed_at": row.completed_at,
    }


def _form_fields(payload: dict) -> dict[str, str]:
    if "fields_encrypted" not in payload:
        fields = payload.get("fields", {})  # Legacy records before encrypted action fields.
    else:
        try:
            fields = json.loads(decrypt_secret(payload["fields_encrypted"]))
        except Exception:
            raise HTTPException(409, "Stored form values could not be restored; reject this action and prepare it again") from None
    if not isinstance(fields, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in fields.items()):
        raise HTTPException(409, "Stored form values are invalid; reject this action and prepare it again")
    return fields


def _public_action_payload(payload: dict) -> dict:
    if "fields_encrypted" not in payload and "fields" not in payload:
        return payload
    return {key: value for key, value in payload.items() if key != "fields_encrypted"} | {
        "fields": _form_fields(payload)
    }


def _expire_pending_actions(db: Session, session: WorkSession) -> None:
    now = datetime.now(timezone.utc)
    db.execute(
        update(WorkAction)
        .where(WorkAction.session_id == session.id, WorkAction.username == session.username,
               WorkAction.status == "awaiting_approval", WorkAction.created_at <= now - BROWSER_APPROVAL_WINDOW)
        .values(status="expired", completed_at=now,
                error="Approval expired. Inspect the current destination and prepare a new action.")
        .execution_options(synchronize_session="fetch")
    )
    db.commit()


def _reconcile_stale_actions(db: Session, session: WorkSession) -> None:
    _expire_pending_actions(db, session)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)
    retryable_read = (WorkAction.action_type.in_(["navigate", "read"])) & (session.runtime_mode != "interactive")
    db.execute(
        update(WorkAction)
        .where(WorkAction.session_id == session.id, WorkAction.username == session.username,
               WorkAction.status == "running",
               func.coalesce(WorkAction.started_at, WorkAction.created_at) <= cutoff)
        .values(status=case((retryable_read, "failed"), else_="outcome_unknown"),
                completed_at=datetime.now(timezone.utc),
                error=case((retryable_read, "Page read stopped or exceeded its execution window. You can retry it."),
                           else_="Execution stopped or exceeded its safety window. Verify the destination before starting another action."))
    )
    db.commit()


def _settle_action(db: Session, row: WorkAction, status: str,
                           *, result: dict | None = None, error: str | None = None) -> None:
    claimed = db.execute(
        update(WorkAction)
        .where(WorkAction.id == row.id, WorkAction.status == "running")
        .values(status=status, result_json=result, error=error, completed_at=datetime.now(timezone.utc))
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Action was reconciled while executing; inspect its current status")
    db.commit()
    db.refresh(row)


def _session_out(db: Session, row: WorkSession, include_actions: bool = False) -> dict:
    result = {
        "id": row.id,
        "project_id": row.project_id,
        "current_url": row.current_url,
        "title": row.title,
        "text_excerpt": row.text_excerpt,
        "runtime_mode": row.runtime_mode,
        "page": row.page_json,
        "screenshot_available": bool(row.screenshot_path),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
    if include_actions:
        result["actions"] = [
            _action_out(action)
            for action in db.query(WorkAction)
            .filter_by(session_id=row.id, username=row.username)
            .order_by(WorkAction.created_at)
            .all()
        ]
    return result


def _apply_page(session: WorkSession, page: dict) -> None:
    session.current_url = page["url"]
    session.title = page["title"]
    session.text_excerpt = page["text"][:20_000]
    session.updated_at = datetime.now(timezone.utc)


@router.post("/sessions", status_code=201)
def create_session(body: SessionCreate, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.project_id and not db.query(Project).filter_by(id=body.project_id, username=current_user).first():
        raise HTTPException(404, "Project not found")
    _require_work_access(db, current_user)
    if db.query(WorkSession).filter_by(username=current_user).count() >= 100:
        raise HTTPException(429, "Work session limit reached; remove or reuse an existing session")
    row = WorkSession(
        id=uuid4().hex,
        username=current_user,
        project_id=body.project_id,
        current_url=body.url,
        title="",
        text_excerpt="",
        runtime_mode=body.runtime_mode,
    )
    if body.runtime_mode == "interactive":
        page = interactive_browser.execute(row, "navigate", url=body.url)
    else:
        page = page_dict(fetch(body.url))
        _apply_page(row, page)
    db.add(row)
    db.add(
        WorkAction(
            id=uuid4().hex,
            session_id=row.id,
            username=current_user,
            action_type="open_interactive" if body.runtime_mode == "interactive" else "open",
            status="completed",
            target_url=page["url"],
            payload_json={},
            result_json=page if body.runtime_mode == "interactive" else {
                k: page[k] for k in ("url", "title", "forms", "status_code", "truncated")
            },
            completed_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    db.refresh(row)
    return {**_session_out(db, row), "page": page}


@router.get("/sessions/{session_id}/screenshot")
def get_session_screenshot(
    session_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db),
):
    session = _session(db, current_user, session_id)
    if session.runtime_mode != "interactive" or not session.screenshot_path:
        raise HTTPException(404, "Browser screenshot not found")
    screenshot = interactive_browser.screenshot_file(session)
    return FileResponse(screenshot, media_type="image/png", filename=f"falcon-work-{session.id}.png")


@router.get("/sessions")
def list_sessions(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "sessions": [
            _session_out(db, row)
            for row in db.query(WorkSession)
            .filter_by(username=current_user)
            .order_by(WorkSession.updated_at.desc())
            .limit(100)
            .all()
        ]
    }


@router.get("/sessions/{session_id}")
def get_session(session_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    session = _session(db, current_user, session_id)
    _reconcile_stale_actions(db, session)
    return _session_out(db, session, include_actions=True)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = _session(db, current_user, session_id)
    if row.runtime_mode == "interactive":
        interactive_browser.delete_session_data(row)
    db.query(WorkAction).filter_by(session_id=row.id, username=current_user).delete()
    db.delete(row)
    db.commit()


@router.post("/sessions/{session_id}/actions")
def create_action(
    session_id: str, body: ActionCreate, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)
):
    session = _session(db, current_user, session_id)
    _require_work_access(db, current_user)
    if session.runtime_mode == "interactive":
        if body.action_type not in {"navigate", "observe", "click", "type", "select", "upload", "scroll", "press"}:
            raise HTTPException(422, "This action is not supported by the interactive browser")
        target_description = body.key
        target_element = None
        if body.action_type == "click":
            element = interactive_browser.describe_ref(session, body.ref or "")
            target_element = interactive_browser.target_identity(element)
            target_description = f"{element.get('role')} {element.get('name')} {element.get('type')}"
        requires_approval = interactive_browser.action_requires_approval(body.action_type, target_description)
        row = WorkAction(
            id=uuid4().hex, session_id=session.id, username=current_user,
            action_type=body.action_type,
            status="awaiting_approval" if requires_approval else "running",
            started_at=None if requires_approval else datetime.now(timezone.utc),
            target_url=body.url or session.current_url,
            payload_json={
                "ref": body.ref, "value_length": len(body.value or ""), "key": body.key,
                "target_description": target_description, "target_element": target_element,
                "project_file": body.project_file,
            },
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        if requires_approval:
            return {**_action_out(row), "approval": {"authorized": False, "reason": "External-effect browser action requires approval"}}
        try:
            upload_name = None
            upload_content = None
            if body.action_type == "upload":
                if not session.project_id or not body.project_file:
                    raise HTTPException(422, "Uploads require a project-owned file path")
                source = code_workspace.read_file(db, session.project_id, current_user, body.project_file)
                upload_name = source["path"].replace("\\", "/").rsplit("/", 1)[-1]
                upload_content = source["content"].encode("utf-8")
            page = interactive_browser.execute(
                session, body.action_type, url=body.url, ref=body.ref, value=body.value, key=body.key,
                expected_target=target_element,
                upload_name=upload_name, upload_content=upload_content,
            )
        except Exception as exc:
            _settle_action(db, row, "failed", error=(
                exc.detail if isinstance(exc, HTTPException) else "Interactive browser action failed"
            ))
            raise
        _settle_action(db, row, "completed", result=page)
        return {**_action_out(row), "page": page}
    target_url = body.url or session.current_url
    policy = computer_use_policy.evaluate(
        Action(kind=body.action_type, target=target_url, requires_confirmation=body.action_type == "submit_form")
    )
    if not policy["authorized"] and body.action_type != "submit_form":
        raise HTTPException(403, policy["reason"])
    fields = validate_form_fields(body.fields) if body.action_type == "submit_form" else body.fields
    row = WorkAction(
        id=uuid4().hex,
        session_id=session.id,
        username=current_user,
        action_type=body.action_type,
        status="awaiting_approval" if body.action_type == "submit_form" else "running",
        started_at=None if body.action_type == "submit_form" else datetime.now(timezone.utc),
        target_url=target_url,
        payload_json=({"method": body.method, "fields_encrypted": encrypt_secret(json.dumps(fields, separators=(",", ":")))}
                      if body.action_type == "submit_form" else {"method": body.method}),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    if body.action_type == "submit_form":
        return {**_action_out(row), "approval": policy}
    try:
        page = page_dict(fetch(target_url))
        _apply_page(session, page)
    except Exception as exc:
        _settle_action(db, row, "failed", error=exc.detail if isinstance(exc, HTTPException) else "Page read failed")
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(502, "Page read failed") from None
    _settle_action(db, row, "completed", result={
        k: page[k] for k in ("url", "title", "forms", "status_code", "truncated")
    })
    return {**_action_out(row), "page": page}


@router.post("/sessions/{session_id}/actions/{action_id}/approve")
def approve_action(
    session_id: str, action_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)
):
    session = _session(db, current_user, session_id)
    row = db.query(WorkAction).filter_by(id=action_id, session_id=session.id, username=current_user).first()
    if not row:
        raise HTTPException(404, "Work action not found")
    _require_work_access(db, current_user)
    _expire_pending_actions(db, session)
    db.refresh(row)
    if row.status == "expired":
        raise HTTPException(409, "Approval expired. Inspect the current destination and prepare a new action.")
    interactive = session.runtime_mode == "interactive"
    if row.status != "awaiting_approval" or (not interactive and row.action_type != "submit_form"):
        raise HTTPException(409, "Only a pending consequential browser action can be approved")
    payload = row.payload_json or {}
    # Restore locally before claiming execution: no remote action has happened on failure.
    fields = _form_fields(payload) if not interactive else None
    claimed = db.execute(
        update(WorkAction)
        .where(
            WorkAction.id == row.id,
            WorkAction.session_id == session.id,
            WorkAction.username == current_user,
            WorkAction.status == "awaiting_approval",
            WorkAction.created_at > datetime.now(timezone.utc) - BROWSER_APPROVAL_WINDOW,
        )
        .values(status="running", started_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session="fetch")
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "This Work action was already approved or changed")
    db.commit()
    db.refresh(row)
    try:
        if interactive:
            page = interactive_browser.execute(
                session, row.action_type, url=row.target_url,
                ref=payload.get("ref"), value=None, key=payload.get("key"),
                expected_target=payload.get("target_element"),
            )
            _settle_action(db, row, "completed", result=page)
            return {**_action_out(row), "page": page}
        page = page_dict(submit(row.target_url, payload.get("method") or "get", fields))
        _apply_page(session, page)
        _settle_action(db, row, "completed", result={
            k: page[k] for k in ("url", "title", "forms", "status_code", "truncated")
        })
        return {**_action_out(row), "page": page}
    except Exception:
        message = "The external action may have completed. Verify the destination before starting another action."
        _settle_action(db, row, "outcome_unknown", error=message)
        raise HTTPException(502, message) from None


@router.post("/sessions/{session_id}/actions/{action_id}/reject")
def reject_action(
    session_id: str, action_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)
):
    session = _session(db, current_user, session_id)
    row = db.query(WorkAction).filter_by(id=action_id, session_id=session.id, username=current_user).first()
    if row is None:
        raise HTTPException(404, "Work action not found")
    claimed = db.execute(
        update(WorkAction)
        .where(
            WorkAction.id == row.id,
            WorkAction.session_id == session.id,
            WorkAction.username == current_user,
            WorkAction.status == "awaiting_approval",
        )
        .values(status="rejected", completed_at=datetime.now(timezone.utc))
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Only a pending browser action can be rejected")
    db.commit()
    db.refresh(row)
    return _action_out(row)


@router.post("/sessions/{session_id}/actions/{action_id}/retry", status_code=201)
def retry_action(
    session_id: str,
    action_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _session(db, current_user, session_id)
    original = db.query(WorkAction).filter_by(id=action_id, session_id=session.id, username=current_user).first()
    if not original:
        raise HTTPException(404, "Work action not found")
    _require_work_access(db, current_user)
    if original.status != "failed" or original.action_type not in {"navigate", "read", "submit_form"}:
        raise HTTPException(409, "Only a failed executable Work action can be retried")
    if session.runtime_mode == "interactive" and original.action_type != "navigate":
        raise HTTPException(409, "Only failed navigation can be retried in an interactive session")
    original_payload = original.payload_json or {}
    payload = {
        "method": original_payload.get("method"),
        "retry_of": original.id,
    }
    if original.action_type == "submit_form":
        payload["fields_encrypted"] = encrypt_secret(json.dumps(_form_fields(original_payload), separators=(",", ":")))
    row = WorkAction(
        id=uuid4().hex,
        session_id=session.id,
        username=current_user,
        action_type=original.action_type,
        status="awaiting_approval" if original.action_type == "submit_form" else "running",
        started_at=None if original.action_type == "submit_form" else datetime.now(timezone.utc),
        target_url=original.target_url,
        payload_json=payload,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    if row.action_type == "submit_form":
        policy = computer_use_policy.evaluate(
            Action(kind="submit_form", target=row.target_url, requires_confirmation=True)
        )
        return {**_action_out(row), "approval": policy}
    try:
        if session.runtime_mode == "interactive":
            page = interactive_browser.execute(session, "navigate", url=row.target_url)
            result = page
        else:
            page = page_dict(fetch(row.target_url))
            _apply_page(session, page)
            result = {k: page[k] for k in ("url", "title", "forms", "status_code", "truncated")}
    except Exception as exc:
        _settle_action(db, row, "failed", error=exc.detail if isinstance(exc, HTTPException) else "Page read failed")
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(502, "Page read failed") from None
    _settle_action(db, row, "completed", result=result)
    return {**_action_out(row), "page": page}
