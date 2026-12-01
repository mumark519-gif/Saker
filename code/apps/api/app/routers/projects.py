from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import Project, User
from app.schemas import ProjectCreate, ProjectOut
from app.services.entitlements import limits_for
from app.services.files import ensure_seed_files

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Project]:
    return db.query(Project).filter(Project.owner_id == user.id).order_by(Project.created_at.desc()).all()


@router.post("", response_model=ProjectOut)
def create_project(
    body: ProjectCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> Project:
    count = db.query(Project).filter(Project.owner_id == user.id).count()
    if count >= limits_for(user)["projects"]:
        raise HTTPException(status_code=403, detail="Project limit reached for current plan")
    project = Project(owner_id=user.id, name=body.name.strip(), description=body.description or "")
    db.add(project)
    db.commit()
    db.refresh(project)
    ensure_seed_files(project.id, project.name)
    return project


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> Project:
    return owned_project(db, user, project_id)


@router.delete("/{project_id}")
def delete_project(
    project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    project = owned_project(db, user, project_id)
    db.delete(project)
    db.commit()
    return {"ok": True}
