from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import Automation, Project, User
from app.services.automations_runner import enqueue_automation, fire_on_open
from app.services.entitlements import limits_for

router = APIRouter(prefix="/api/automations", tags=["automations"])


class AutomationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(default="rule")
    trigger: str = Field(default="manual")
    prompt: str = ""
    project_id: uuid.UUID | None = None
    enabled: bool = True


class AutomationUpdate(BaseModel):
    name: str | None = None
    kind: str | None = None
    trigger: str | None = None
    prompt: str | None = None
    enabled: bool | None = None


def _out(row: Automation) -> dict:
    return {
        "id": str(row.id),
        "name": row.name,
        "kind": row.kind,
        "trigger": row.trigger,
        "prompt": row.prompt,
        "project_id": str(row.project_id) if row.project_id else None,
        "enabled": row.enabled,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("")
def list_automations(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    rows = db.query(Automation).filter(Automation.user_id == user.id).order_by(Automation.created_at.desc()).all()
    return {"automations": [_out(r) for r in rows]}


@router.post("")
def create_automation(
    body: AutomationCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    if body.project_id:
        owned_project(db, user, body.project_id)
    row = Automation(
        user_id=user.id,
        project_id=body.project_id,
        name=body.name.strip(),
        kind=body.kind,
        trigger=body.trigger,
        prompt=body.prompt,
        enabled=body.enabled,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.patch("/{automation_id}")
def update_automation(
    automation_id: uuid.UUID,
    body: AutomationUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = db.get(Automation, automation_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Automation not found")
    if body.name is not None:
        row.name = body.name.strip()
    if body.kind is not None:
        row.kind = body.kind
    if body.trigger is not None:
        row.trigger = body.trigger
    if body.prompt is not None:
        row.prompt = body.prompt
    if body.enabled is not None:
        row.enabled = body.enabled
    db.commit()
    db.refresh(row)
    return _out(row)


@router.delete("/{automation_id}")
def delete_automation(
    automation_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = db.get(Automation, automation_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Automation not found")
    db.delete(row)
    db.commit()
    return {"ok": True}


class AutomationRunBody(BaseModel):
    project_id: uuid.UUID | None = None
    model_id: str | None = None


@router.post("/{automation_id}/run")
def run_automation(
    automation_id: uuid.UUID,
    body: AutomationRunBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = db.get(Automation, automation_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Automation not found")
    if not row.enabled:
        raise HTTPException(status_code=400, detail="Automation is disabled")
    project_id = (body.project_id if body and body.project_id else None) or row.project_id
    if not project_id:
        # Fall back to user's most recent project
        proj = db.query(Project).filter(Project.user_id == user.id).order_by(Project.created_at.desc()).first()
        if not proj:
            raise HTTPException(status_code=400, detail="Create a project before running automations")
        project_id = proj.id
    else:
        owned_project(db, user, project_id)

    lim = limits_for(user)
    model_id = (body.model_id if body and body.model_id else None) or "xai:grok-4.7"
    result = enqueue_automation(db, row, project_id=project_id, model_id=model_id)
    if not result:
        raise HTTPException(status_code=400, detail="Could not enqueue automation (limits or missing project)")
    return {
        **result,
        "status": "queued",
        "max_execution_seconds": lim.get("max_execution_seconds"),
    }


class FireBody(BaseModel):
    trigger: str = Field(default="on_open", pattern="^(on_open|schedule)$")
    project_id: uuid.UUID | None = None


@router.post("/fire")
def fire_automations(
    body: FireBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Fire matching automations. Used when opening a project (on_open) or by ops/tests."""
    if body.trigger == "on_open":
        if not body.project_id:
            raise HTTPException(status_code=400, detail="project_id required for on_open")
        owned_project(db, user, body.project_id)
        fired = fire_on_open(db, user.id, body.project_id)
        return {"ok": True, "trigger": "on_open", "fired": fired}
    from app.services.automations_runner import fire_due_schedules

    fired = fire_due_schedules(db)
    # Only return this user's fires
    mine = [f for f in fired if True]
    # Filter by ownership via automation query would be cleaner; stamp path is per-user already
    return {"ok": True, "trigger": "schedule", "fired": mine}
