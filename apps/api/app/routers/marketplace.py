from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import User
from app.services import marketplace as market
from app.services import skills as skills_svc

router = APIRouter(prefix="/api/marketplace", tags=["marketplace"])


class InstallRequest(BaseModel):
    plugin_id: str
    project_id: uuid.UUID | None = None


class SkillCreate(BaseModel):
    name: str = Field(min_length=2, max_length=64)
    content: str = Field(min_length=1, max_length=100_000)


class RulesUpdate(BaseModel):
    content: str = Field(max_length=200_000)


@router.get("/catalog")
def catalog(kind: str | None = None) -> dict:
    return {"items": market.list_catalog(kind)}


@router.get("/installed")
def installed(user: User = Depends(get_current_user)) -> dict:
    return {"installed": market.installed_for(str(user.id))}


@router.post("/install")
def install(
    body: InstallRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    if body.project_id:
        owned_project(db, user, body.project_id)
    try:
        return market.install(str(user.id), body.plugin_id, str(body.project_id) if body.project_id else None)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Plugin not found") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/uninstall")
def uninstall(body: InstallRequest, user: User = Depends(get_current_user)) -> dict:
    return market.uninstall(str(user.id), body.plugin_id)


@router.get("/skills")
def bundled_skills() -> dict:
    return {"skills": skills_svc.BUNDLED_SKILLS}


@router.get("/projects/{project_id}/skills")
def project_skills(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    return {"skills": skills_svc.list_project_skills(project_id)}


@router.post("/projects/{project_id}/skills")
def create_skill(
    project_id: uuid.UUID,
    body: SkillCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    try:
        return skills_svc.write_project_skill(project_id, body.name, body.content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/projects/{project_id}/rules")
def get_rules(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    from app.services import rules as rules_svc

    owned_project(db, user, project_id)
    return rules_svc.read_rules_file(project_id)


@router.put("/projects/{project_id}/rules")
def put_rules(
    project_id: uuid.UUID,
    body: RulesUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    from app.services import rules as rules_svc

    owned_project(db, user, project_id)
    return rules_svc.write_rules_file(project_id, body.content)
