from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import User
from app.schemas import FileSearchRequest, FileWriteRequest
from app.services import files as file_service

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
