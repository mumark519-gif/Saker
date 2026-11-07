from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import AuditLogRecord, SkillInstallation
from app.services.skill_service import SkillExecutionError, create_skill_work, execute_skill, get_skill
from app.skills import list_skills

router = APIRouter(prefix="/skills", tags=["skills"])


class SkillRunRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=20000)
    context: dict = Field(default_factory=dict)


class SkillInstallationRequest(BaseModel):
    enabled: bool


class SkillWorkRequest(BaseModel):
    project_id: str = Field(min_length=1, max_length=128)
    instruction: str = Field(min_length=1, max_length=18000)


@router.post("/{skill_id}/work", status_code=201)
def skill_work(
    skill_id: str, body: SkillWorkRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)
):
    from app.services.work_core import serialize_job

    if not body.instruction.strip():
        raise HTTPException(422, "Instruction is required")
    try:
        job = create_skill_work(db, current_user, skill_id, body.project_id, body.instruction)
        return serialize_job(db, job)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def owned_skill(db: Session, username: str, skill: dict) -> dict:
    row = db.get(SkillInstallation, (username, skill["id"]))
    return {**skill, "enabled": bool(row and row.enabled), "installed_version": row.installed_version if row else None}


@router.get("")
def get_skills(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"skills": [owned_skill(db, current_user, skill) for skill in list_skills()]}


@router.get("/{skill_id}")
def get_skill_route(skill_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    skill = get_skill(skill_id)
    if not skill:
        raise HTTPException(404, "Skill not found")
    return {"skill": owned_skill(db, current_user, skill.__dict__)}


@router.put("/{skill_id}/installation")
def set_skill_installation(
    skill_id: str,
    body: SkillInstallationRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    skill = get_skill(skill_id)
    if not skill:
        raise HTTPException(404, "Skill not found")
    row = db.get(SkillInstallation, (current_user, skill_id))
    if row is None:
        row = SkillInstallation(username=current_user, skill_id=skill_id)
        db.add(row)
    row.enabled = int(body.enabled)
    row.installed_version = skill.version
    row.updated_at = datetime.now(timezone.utc)
    db.add(
        AuditLogRecord(
            username=current_user,
            event="skill.enabled" if body.enabled else "skill.disabled",
            details={"skill_id": skill_id, "version": skill.version},
        )
    )
    db.commit()
    return {"skill": owned_skill(db, current_user, skill.__dict__)}


@router.post("/{skill_id}/run")
def run_skill(
    skill_id: str, body: SkillRunRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)
):
    skill = get_skill(skill_id)
    if not skill:
        raise HTTPException(404, "Skill not found")
    installation = db.get(SkillInstallation, (current_user, skill_id))
    if not installation or not installation.enabled:
        raise HTTPException(403, "Enable this skill before running it.")
    if installation.installed_version != skill.version:
        raise HTTPException(403, "Enable the current skill version before running it.")
    try:
        return execute_skill(skill_id, body.instruction, body.context, username=current_user)
    except SkillExecutionError as exc:
        raise HTTPException(400, str(exc)) from exc
