from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.core.settings import settings
from app.database import get_db
from app.models import AgentTask, AuditLogRecord, Organization, Subscription, UsageRecord, User
from app.services.runtime_heartbeat import runtime_status

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/runtime")
def runtime(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    admin_user(db, current_user)
    return runtime_status(db)


def admin_user(_db: Session, user: str) -> str:
    # Workspace roles are tenant-scoped and must never grant access to global
    # platform data. Platform administration is an independent, explicit
    # deployment-level authority and defaults to nobody.
    if user not in settings.platform_admin_users:
        raise HTTPException(403, "Platform administrator permission required")
    return user


@router.get("/overview")
def overview(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    admin_user(db, current_user)
    return {
        "users": db.query(User).count(),
        "organizations": db.query(Organization).count(),
        "subscriptions": db.query(Subscription).count(),
        "usage_records": db.query(UsageRecord).count(),
        "tasks": db.query(AgentTask).count(),
    }


@router.get("/users")
def users(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    admin_user(db, current_user)
    return [
        {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "email_verified": bool(user.email_verified),
            "mfa": bool(user.mfa_required),
        }
        for user in db.query(User).order_by(User.id.desc()).limit(500).all()
    ]


@router.get("/tasks")
def tasks(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    admin_user(db, current_user)
    return [
        {
            "id": task.id,
            "username": task.username,
            "goal": task.goal,
            "status": task.status,
            "created_at": task.created_at,
        }
        for task in db.query(AgentTask).order_by(AgentTask.created_at.desc()).limit(500).all()
    ]


@router.get("/audit")
def audit(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    admin_user(db, current_user)
    return [
        {
            "id": record.id,
            "username": record.username,
            "event": record.event,
            "details": record.details,
            "created_at": record.created_at,
        }
        for record in (
            db.query(AuditLogRecord)
            .order_by(AuditLogRecord.created_at.desc())
            .limit(500)
            .all()
        )
    ]
