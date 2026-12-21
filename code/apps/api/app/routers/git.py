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
    message: str = Field(min_length=1, max_length=5000)
    all: bool = False
    amend: bool = False


class AddBody(BaseModel):
    paths: list[str] | None = None


class CheckoutBody(BaseModel):
    branch: str = Field(min_length=1, max_length=200)
    create: bool = False


class ActionBody(BaseModel):
    action: str = Field(min_length=1, max_length=20)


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
    return gitops.commit(project_id, body.message, all_changes=body.all, amend=body.amend)


@router.get("/log")
def git_log(
    project_id: uuid.UUID,
    limit: int = 20,
    path: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    return gitops.log(project_id, limit=limit, path=path)


@router.get("/branches")
def git_branches(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.branch_list(project_id)


@router.post("/unstage")
def git_unstage(project_id: uuid.UUID, body: AddBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.unstage(project_id, body.paths)


@router.post("/discard")
def git_discard(project_id: uuid.UUID, body: AddBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.discard(project_id, body.paths or [])


@router.get("/file")
def git_file(project_id: uuid.UUID, path: str, ref: str = "HEAD", db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.file_at(project_id, path, ref)


@router.get("/blame")
def git_blame(project_id: uuid.UUID, path: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.blame(project_id, path)


@router.get("/commits/{sha}")
def git_commit_files(project_id: uuid.UUID, sha: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.commit_files(project_id, sha)


@router.post("/checkout")
def git_checkout(project_id: uuid.UUID, body: CheckoutBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.checkout(project_id, body.branch, create=body.create)


@router.post("/stash")
def git_stash(project_id: uuid.UUID, body: ActionBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return gitops.stash(project_id, body.action)


@router.post("/sync")
def git_sync(project_id: uuid.UUID, body: ActionBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Fetch, pull or push."""
    from app.routers.github import _optional_token

    owned_project(db, user, project_id)
    return gitops.sync(project_id, body.action, _optional_token(db, user))
