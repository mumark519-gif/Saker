from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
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
    # Parallel sessions don't count: they're copies of a project, with their own limit.
    count = db.query(Project).filter(Project.owner_id == user.id, Project.parent_project_id.is_(None)).count()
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


# ---------- Upload a whole folder from the person's computer into a project ----------

_SKIP_PARTS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".DS_Store"}
_MAX_FILE = 5 * 1024 * 1024
_MAX_BATCH = 40 * 1024 * 1024


@router.post("/{project_id}/import")
async def import_files(
    project_id: uuid.UUID,
    files: list[UploadFile] = File(...),
    paths: list[str] = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Write uploaded files at their folder paths (binary-safe). Sent in batches by the web app."""
    from app.services.files import resolve_safe

    if owned_project(db, user, project_id).local_path:
        raise HTTPException(status_code=400, detail="This project is already a folder on your computer.")
    if len(files) != len(paths) or len(files) > 200:
        raise HTTPException(status_code=400, detail="Send up to 200 files at a time, each with its path.")
    written, skipped, total = 0, 0, 0
    for upload, rel in zip(files, paths):
        rel = (rel or "").replace("\\", "/").lstrip("/")
        if not rel or any(part in _SKIP_PARTS for part in rel.split("/")):
            skipped += 1
            continue
        data = await upload.read()
        total += len(data)
        if len(data) > _MAX_FILE or total > _MAX_BATCH:
            skipped += 1
            continue
        target = resolve_safe(project_id, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written += 1
    return {"written": written, "skipped": skipped}


# ---------- Parallel sessions (like Claude Code's worktrees) ----------

class ParallelSessionCreate(BaseModel):
    name: str = Field(default="", max_length=80)


@router.get("/{project_id}/sessions")
def list_sessions(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    from app.services import parallel

    project = owned_project(db, user, project_id)
    return {"sessions": [parallel.describe(db, p) for p in parallel.sessions(db, project)]}


@router.post("/{project_id}/sessions", response_model=ProjectOut)
def start_session(project_id: uuid.UUID, body: ParallelSessionCreate, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)) -> Project:
    from app.services import parallel

    return parallel.start(db, user, owned_project(db, user, project_id), body.name)
