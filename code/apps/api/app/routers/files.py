from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import User
from app.schemas import ExecuteRequest, FileSearchRequest, FileWriteRequest, MkdirRequest, RenameRequest
from app.services import files as file_service
from app.services.sandbox import run_command, sandbox_status

router = APIRouter(prefix="/api/projects/{project_id}/files", tags=["files"])


@router.get("/tree")
def tree(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return {"entries": file_service.list_tree(project_id)}


@router.get("/content")
def content(
    project_id: uuid.UUID,
    path: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    return {"path": path, "content": file_service.read_file(project_id, path)}


@router.put("/content")
def write(
    project_id: uuid.UUID,
    body: FileWriteRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    file_service.write_file(project_id, body.path, body.content)
    return {"ok": True, "path": body.path}


@router.post("/mkdir")
def make_dir(
    project_id: uuid.UUID,
    body: MkdirRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    file_service.mkdir(project_id, body.path)
    return {"ok": True, "path": body.path}


@router.post("/rename")
def rename(
    project_id: uuid.UUID,
    body: RenameRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    file_service.rename_path(project_id, body.from_path, body.to_path)
    return {"ok": True, "from": body.from_path, "to": body.to_path}


@router.delete("/content")
def delete_file(
    project_id: uuid.UUID,
    path: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    file_service.delete_path(project_id, path)
    return {"ok": True}


@router.post("/search")
def search(
    project_id: uuid.UUID,
    body: FileSearchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    return {"hits": file_service.search_files(project_id, body.query, body.limit)}


@router.post("/execute")
def execute(
    project_id: uuid.UUID,
    body: ExecuteRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    result = run_command(project_id, body.command, approved=body.approved)
    return {
        "ok": result.ok,
        "blocked": result.blocked,
        "reason": result.reason,
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "sandbox": sandbox_status(),
    }
