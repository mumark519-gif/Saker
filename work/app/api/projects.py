from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import (
    AgentDefinition,
    AgentTask,
    AuditLogRecord,
    Automation,
    Chat,
    CodeFile,
    CodeProposal,
    CodeWorkspace,
    DocumentFile,
    EditableArtifact,
    FinanceWatchlist,
    Project,
    ProjectMember,
    ResearchRunRecord,
    ScheduledTask,
    WorkApproval,
    WorkCheckpoint,
    WorkJob,
    WorkJobEvent,
    WorkMission,
    WorkMissionRun,
    WorkObservation,
    WorkSession,
    WorkStep,
)

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    instructions: str = ""
    context: dict = Field(default_factory=dict)


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    instructions: str | None = None
    context: dict | None = None


def out(project: Project) -> dict:
    return {
        "id": project.id, "name": project.name, "description": project.description,
        "instructions": project.instructions, "context": project.context_json,
        "created_at": project.created_at, "updated_at": project.updated_at,
    }


def own(db: Session, project_id: str, username: str) -> Project:
    project = db.query(Project).filter(
        Project.id == project_id, Project.username == username
    ).first()
    if not project:
        # Do not reveal whether another user's project exists.
        raise HTTPException(404, "Project not found")
    return project


@router.post("")
def create(body: ProjectCreate, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    project = Project(
        id=uuid4().hex, username=current_user, name=body.name,
        description=body.description, instructions=body.instructions,
        context_json=body.context, created_at=now, updated_at=now,
    )
    db.add(project)
    db.add(ProjectMember(project_id=project.id, username=current_user, role="owner"))
    db.commit()
    db.refresh(project)
    return out(project)


@router.get("")
def list_(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    projects = db.query(Project).filter(Project.username == current_user).order_by(
        Project.updated_at.desc()
    ).all()
    return [out(project) for project in projects]


@router.get("/{project_id}")
def get(project_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return out(own(db, project_id, current_user))


@router.patch("/{project_id}")
def update(
    project_id: str, body: ProjectUpdate,
    current_user: str = Depends(get_current_user), db: Session = Depends(get_db),
):
    project = own(db, project_id, current_user)
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(project, "context_json" if key == "context" else key, value)
    project.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(project)
    return out(project)


@router.delete("/{project_id}")
def delete(
    project_id: str, current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete an owned project while preserving its durable user outputs."""
    project = own(db, project_id, current_user)
    detached_counts: dict[str, int] = {}
    detachable = (
        Chat, DocumentFile, AgentTask, FinanceWatchlist, Automation,
        ScheduledTask, WorkSession, AgentDefinition, ResearchRunRecord,
        EditableArtifact,
    )
    for model in detachable:
        detached_counts[model.__tablename__] = db.query(model).filter(
            model.project_id == project_id
        ).update({model.project_id: None}, synchronize_session=False)

    # Explicit order works consistently even when database cascades are disabled.
    work_job_ids = [
        row[0] for row in db.query(WorkJob.id).filter(WorkJob.project_id == project_id).all()
    ]
    work_step_ids = [
        row[0] for row in db.query(WorkStep.id).filter(WorkStep.job_id.in_(work_job_ids)).all()
    ] if work_job_ids else []
    mission_ids = [
        row[0] for row in db.query(WorkMission.id).filter(WorkMission.project_id == project_id).all()
    ]
    mission_runs_deleted = db.query(WorkMissionRun).filter(
        WorkMissionRun.mission_id.in_(mission_ids)
    ).delete(synchronize_session=False) if mission_ids else 0
    missions_deleted = db.query(WorkMission).filter(
        WorkMission.id.in_(mission_ids)
    ).delete(synchronize_session=False) if mission_ids else 0
    work_events_deleted = db.query(WorkJobEvent).filter(
        WorkJobEvent.job_id.in_(work_job_ids)
    ).delete(synchronize_session=False) if work_job_ids else 0
    work_checkpoints_deleted = db.query(WorkCheckpoint).filter(
        WorkCheckpoint.job_id.in_(work_job_ids)
    ).delete(synchronize_session=False) if work_job_ids else 0
    work_approvals_deleted = db.query(WorkApproval).filter(
        WorkApproval.job_id.in_(work_job_ids)
    ).delete(synchronize_session=False) if work_job_ids else 0
    work_observations_deleted = db.query(WorkObservation).filter(
        WorkObservation.job_id.in_(work_job_ids)
    ).delete(synchronize_session=False) if work_job_ids else 0
    work_steps_deleted = db.query(WorkStep).filter(
        WorkStep.id.in_(work_step_ids)
    ).delete(synchronize_session=False) if work_step_ids else 0
    work_jobs_deleted = db.query(WorkJob).filter(
        WorkJob.id.in_(work_job_ids)
    ).delete(synchronize_session=False) if work_job_ids else 0
    proposals_deleted = db.query(CodeProposal).filter(
        CodeProposal.project_id == project_id
    ).delete(synchronize_session=False)
    files_deleted = db.query(CodeFile).filter(
        CodeFile.project_id == project_id
    ).delete(synchronize_session=False)
    workspaces_deleted = db.query(CodeWorkspace).filter(
        CodeWorkspace.project_id == project_id
    ).delete(synchronize_session=False)
    members_deleted = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id
    ).delete(synchronize_session=False)

    db.delete(project)
    db.add(AuditLogRecord(
        username=current_user,
        event="project.deleted",
        details={
            "project_id": project_id,
            "project_name": project.name,
            "detached": detached_counts,
            "deleted": {
                "code_proposals": proposals_deleted, "code_files": files_deleted,
                "code_workspaces": workspaces_deleted,
                "work_jobs": work_jobs_deleted, "work_steps": work_steps_deleted,
                "work_observations": work_observations_deleted,
                "work_approvals": work_approvals_deleted,
                "work_checkpoints": work_checkpoints_deleted,
                "work_events": work_events_deleted,
                "work_missions": missions_deleted,
                "work_mission_runs": mission_runs_deleted,
                "project_members": members_deleted,
            },
        },
    ))
    db.commit()
    return {"message": "Project deleted"}
