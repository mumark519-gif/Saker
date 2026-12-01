from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.deps import get_current_user
from app.models import User
from app.services import extension_host as host

router = APIRouter(prefix="/api/extensions", tags=["extensions"])


@router.get("/catalog")
def catalog(q: str = "", user: User = Depends(get_current_user)) -> dict:
    return {"items": host.search_catalog(q)}


@router.get("/installed")
def installed(user: User = Depends(get_current_user)) -> dict:
    return {"extensions": host.list_installed(str(user.id)), "runtime": host.runtime_contributions(str(user.id))}


class InstallBody(BaseModel):
    extension_id: str


@router.post("/install")
def install(body: InstallBody, user: User = Depends(get_current_user)) -> dict:
    try:
        return host.install_from_catalog(str(user.id), body.extension_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/uninstall")
def uninstall(body: InstallBody, user: User = Depends(get_current_user)) -> dict:
    try:
        return host.uninstall(str(user.id), body.extension_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class EnableBody(BaseModel):
    extension_id: str
    enabled: bool = True


@router.post("/enable")
def enable(body: EnableBody, user: User = Depends(get_current_user)) -> dict:
    try:
        return host.set_enabled(str(user.id), body.extension_id, body.enabled)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
