"""Artifacts as pages: a private live preview, and shared links anyone can open (see services/artifact_pages.py)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.services import artifact_pages, page_runtime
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


# ---------------------------------------------------------------- what pages can do (window.saker)

_OPEN = {"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _page(db: Session, token: str):
    row = artifact_pages.resolve(db, token)
    if row is None:
        raise page_runtime.PageError(404, "This page isn't available any more.")
    return row


def _reply(fn):
    try:
        return JSONResponse(fn(), headers=_OPEN)
    except page_runtime.PageError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status, headers=_OPEN)


async def _body(request: Request) -> dict:
    raw = await request.body()
    if len(raw) > 200_000:
        raise page_runtime.PageError(413, "That's too big.")
    try:
        data = json.loads(raw or b"{}")
    except ValueError as exc:
        raise page_runtime.PageError(422, "Send JSON.") from exc
    if not isinstance(data, dict):
        raise page_runtime.PageError(422, "Send JSON.")
    return data


@router.post("/public/pages/{token}/ai", include_in_schema=False)
async def page_ai(token: str, request: Request, db: Session = Depends(get_db)):
    try:
        body = await _body(request)
    except page_runtime.PageError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status, headers=_OPEN)
    return _reply(lambda: {"text": page_runtime.ask(db, _page(db, token), token, str(body.get("prompt") or ""),
                                                    str(body.get("system") or ""))})


@router.get("/public/pages/{token}/data", include_in_schema=False)
def page_keys(token: str, db: Session = Depends(get_db)):
    return _reply(lambda: {"keys": page_runtime.keys(db, _page(db, token))})


@router.get("/public/pages/{token}/data/{key}", include_in_schema=False)
def page_get(token: str, key: str, db: Session = Depends(get_db)):
    return _reply(lambda: {"value": page_runtime.get(db, _page(db, token), key)})


@router.post("/public/pages/{token}/data/{key}", include_in_schema=False)
async def page_put(token: str, key: str, request: Request, db: Session = Depends(get_db)):
    try:
        body = await _body(request)
    except page_runtime.PageError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status, headers=_OPEN)
    value = None if body.get("remove") else str(body.get("value") if body.get("value") is not None else "")
    return _reply(lambda: (page_runtime.put(db, _page(db, token), token, key, value), {"ok": True})[1])
