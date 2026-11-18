from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import User
from app.services import sandbox_fleet as fleet

router = APIRouter(prefix="/api/fleet", tags=["fleet"])


class ProvisionBody(BaseModel):
    project_id: uuid.UUID
    secrets: dict[str, str] = Field(default_factory=dict)


@router.get("/status")
def status(user: User = Depends(get_current_user)) -> dict:
    return {**fleet.fleet_status(), "mine": [i.to_dict() for i in fleet.list_instances(user_id=str(user.id))]}


@router.post("/sandboxes")
def provision(
    body: ProvisionBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, body.project_id)
    # Never accept provider tokens as secrets from client blindly — allow only KERNEL_* style keys
    safe_secrets = {k: v for k, v in (body.secrets or {}).items() if k.startswith("KERNEL_") and len(v) < 4000}
    try:
        inst = fleet.provision(user_id=user.id, project_id=body.project_id, secrets=safe_secrets)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return inst.to_dict()


@router.post("/sandboxes/{sandbox_id}/heartbeat")
def heartbeat(sandbox_id: str, user: User = Depends(get_current_user)) -> dict:
    try:
        return fleet.heartbeat(sandbox_id, user_id=user.id).to_dict()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Sandbox not found") from exc


@router.delete("/sandboxes/{sandbox_id}")
def terminate(sandbox_id: str, user: User = Depends(get_current_user)) -> dict:
    try:
        return fleet.terminate(sandbox_id, user_id=user.id).to_dict()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Sandbox not found") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


class ExecBody(BaseModel):
    command: str = Field(min_length=1, max_length=4000)


@router.post("/sandboxes/{sandbox_id}/exec")
def exec_cmd(sandbox_id: str, body: ExecBody, user: User = Depends(get_current_user)) -> dict:
    try:
        return fleet.exec_in_sandbox(sandbox_id, body.command, user_id=user.id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Sandbox not found") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
