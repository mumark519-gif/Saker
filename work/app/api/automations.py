from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.enterprise.billing.service import require_feature_http
from app.models import Automation, Project

router = APIRouter(prefix="/automations", tags=["automations"])


class AutomationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    instruction: str = Field(min_length=1, max_length=10000)
    schedule: str | None = Field(default=None, max_length=120)
    enabled: bool = True
    project_id: str | None = None
    approval_required: bool = True
    approved: bool = False


class AutomationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    instruction: str | None = Field(default=None, min_length=1, max_length=10000)
    schedule: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None
    project_id: str | None = None
    approval_required: bool | None = None
    approved: bool | None = None

    @model_validator(mode="after")
    def nonnull_fields(self):
        for name in ("name", "instruction", "enabled", "approval_required", "approved"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


def _require_project(db: Session, username: str, project_id: str | None) -> None:
    if project_id and db.query(Project).filter_by(id=project_id, username=username).first() is None:
        raise HTTPException(404, "Project not found")


def _validate_schedule(schedule: str | None) -> datetime | None:
    if schedule is None:
        return None
    from scripts.scheduler import next_run

    try:
        return next_run(schedule, datetime.now(timezone.utc))
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, "Invalid or unsupported automation schedule") from exc


def serialize(row: Automation) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "instruction": row.instruction,
        "schedule": row.schedule,
        "enabled": bool(row.enabled),
        "project_id": row.project_id,
        "approval_required": bool(row.approval_required),
        "approved": bool(row.approved),
        "last_run_at": row.last_run_at,
        "next_run_at": row.next_run_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.get("")
def list_automations(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Automation).filter_by(username=current_user).order_by(Automation.created_at.desc()).all()
    return {"automations": [serialize(row) for row in rows], "supported": True}


@router.post("")
def create_automation(body: AutomationCreate, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_project(db, current_user, body.project_id)
    _validate_schedule(body.schedule)
    require_feature_http(db, current_user, "automation")
    now = datetime.now(timezone.utc)
    row = Automation(
        id=uuid4().hex,
        username=current_user,
        name=body.name,
        instruction=body.instruction,
        schedule=body.schedule,
        enabled=int(body.enabled),
        project_id=body.project_id,
        approval_required=int(body.approval_required),
        approved=int(body.approved),
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return serialize(row)


@router.patch("/{automation_id}")
def update_automation(automation_id: str, body: AutomationUpdate, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(Automation).filter_by(id=automation_id, username=current_user).first()
    if not row:
        raise HTTPException(404, "Automation not found")
    values = body.model_dump(exclude_unset=True)
    # Stop/recovery operations remain available even for old invalid scope rows.
    if values != {"enabled": False}:
        _require_project(db, current_user, values.get("project_id", row.project_id))
        _validate_schedule(values.get("schedule", row.schedule))
        require_feature_http(db, current_user, "automation")
    for key, value in values.items():
        if key in {"enabled", "approval_required", "approved"} and value is not None:
            value = int(value)
        setattr(row, key, value)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return serialize(row)


@router.delete("/{automation_id}")
def delete_automation(automation_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(Automation).filter_by(id=automation_id, username=current_user).first()
    if not row:
        raise HTTPException(404, "Automation not found")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": automation_id}


@router.post("/{automation_id}/approve")
def approve_automation(automation_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(Automation).filter_by(id=automation_id, username=current_user).first()
    if not row:
        raise HTTPException(404, "Automation not found")
    _require_project(db, current_user, row.project_id)
    _validate_schedule(row.schedule)
    require_feature_http(db, current_user, "automation")
    row.approved = 1
    row.enabled = 1
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return serialize(row)


@router.post("/{automation_id}/revoke-approval")
def revoke_automation_approval(automation_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(Automation).filter_by(id=automation_id, username=current_user).first()
    if not row:
        raise HTTPException(404, "Automation not found")
    row.approved = 0
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return serialize(row)


@router.post("/validate")
def validate_automation(draft: AutomationCreate, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_project(db, current_user, draft.project_id)
    next_occurrence = _validate_schedule(draft.schedule)
    return {
        "valid": True,
        "automation": draft.model_dump(),
        "approval_required": bool(draft.approval_required),
        "next_run_at": next_occurrence,
        "execution_note": "Validation does not activate or execute this automation. Dispatch requires paid access and the configured worker/scheduler runtime.",
    }
