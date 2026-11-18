from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import User
from app.services import gitops

router = APIRouter(prefix="/api/projects/{project_id}/git", tags=["git"])


class CommitBody(BaseModel):
    message: str = Field(min_length=1, max_length=500)


class AddBody(BaseModel):
    paths: list[str] | None = None


@router.get("/status")
def git_status(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.status(project_id)


@router.post("/init")
def git_init(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.init_repo(project_id)


@router.get("/diff")
def git_diff(
    project_id: uuid.UUID,
    staged: bool = False,
    path: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    return gitops.diff(project_id, staged=staged, path=path)


@router.post("/add")
def git_add(
    project_id: uuid.UUID,
    body: AddBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    return gitops.add(project_id, body.paths)


@router.post("/commit")
def git_commit(
    project_id: uuid.UUID,
    body: CommitBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    return gitops.commit(project_id, body.message)


@router.get("/log")
def git_log(
    project_id: uuid.UUID,
    limit: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    return gitops.log(project_id, limit=limit)


@router.get("/branches")
def git_branches(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.branch_list(project_id)
