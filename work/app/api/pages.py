"""Artifacts as pages: a private live preview, and shared links anyone can open (see services/artifact_pages.py)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.services import artifact_pages
from app.services.editable_artifact_service import owned

router = APIRouter(tags=["pages"])


@router.post("/artifacts/editable/{artifact_id}/preview")
def preview(artifact_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = owned(db, current_user, artifact_id)
    return {"path": f"/api/v1/public/pages/{artifact_pages.preview_token(row.id)}"}


class ShareBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


@router.post("/artifacts/editable/{artifact_id}/share")
def share(artifact_id: str, body: ShareBody, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = owned(db, current_user, artifact_id)
    token = artifact_pages.share(db, row, body.on)
    return {"shared": bool(token), "share_path": f"/p/{token}" if token else None}


@router.get("/public/pages/{token}", response_class=HTMLResponse, include_in_schema=False)
def page(token: str, db: Session = Depends(get_db)):
    row = artifact_pages.resolve(db, token)
    if row is None:
        raise HTTPException(404, "This page isn't shared any more.")
    return HTMLResponse(artifact_pages.render(row, token), headers={
        "Content-Security-Policy": artifact_pages.PAGE_CSP,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
    })


@router.post("/artifacts/shared/{token}/copy", status_code=201)
def copy_shared(token: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Make your own copy of something someone shared (like remixing on Claude). It's yours to change; theirs stays as it is."""
    from app.services.editable_artifact_service import create, serialize

    row = None if token.startswith("pv.") else artifact_pages.resolve(db, token)
    if row is None:
        raise HTTPException(404, "This page isn't shared any more.")
    title = row.title if row.username == current_user else f"{row.title} (copy)"
    return serialize(create(db, current_user, title=title[:200], kind=row.kind, content=row.content, project_id=None))
