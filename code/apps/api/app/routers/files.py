from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import User
from app.schemas import ExecuteRequest, FileSearchRequest, FileWriteRequest, FindRequest, MkdirRequest, RenameRequest, ReplaceRequest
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
    recursive: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, project_id)
    file_service.delete_path(project_id, path, recursive=recursive)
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


@router.post("/find")
def find(project_id: uuid.UUID, body: FindRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Every match in the project, for the editor's search."""
    owned_project(db, user, project_id)
    return file_service.find_all(project_id, body.query, case=body.case, word=body.word, regex=body.regex,
                                 include=body.include, exclude=body.exclude)


@router.post("/replace")
def replace(project_id: uuid.UUID, body: ReplaceRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return file_service.replace_all(project_id, body.paths, body.query, body.replacement, case=body.case, word=body.word, regex=body.regex)


@router.get("/raw")
def raw(project_id: uuid.UUID, path: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Response:
    """A picture's bytes. Only picture types are named, and nothing here can run as a page."""
    owned_project(db, user, project_id)
    kind = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp",
            "ico": "image/x-icon", "bmp": "image/bmp", "avif": "image/avif", "svg": "image/svg+xml"}.get(path.rsplit(".", 1)[-1].lower())
    return Response(file_service.read_raw(project_id, path), media_type=kind or "application/octet-stream",
                    headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
                             "Cache-Control": "private, no-store"})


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


@router.get("/cloud")
def cloud_status(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Whether this project has a cloud computer, and whether it's running."""
    from app.services import cloud_box

    owned_project(db, user, project_id)
    return cloud_box.status(project_id)


@router.get("/preview")
def preview(
    project_id: uuid.UUID,
    port: int = 3000,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """A public link to an app running on ``port`` in the project's cloud computer."""
    from fastapi import HTTPException

    from app.services import cloud_box

    owned_project(db, user, project_id)
    if not cloud_box.enabled():
        raise HTTPException(status_code=503, detail="Live previews need a cloud computer, and none is set up on this server yet.")
    try:
        return {"url": cloud_box.preview_url(project_id, port), "port": port}
    except cloud_box.CloudBoxError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/cloud/stop")
def cloud_stop(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Shut down the project's cloud computer now (it also stops on its own when idle)."""
    from app.services import cloud_box

    owned_project(db, user, project_id)
    return {"stopped": cloud_box.stop(project_id)}
