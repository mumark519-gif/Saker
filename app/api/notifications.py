"""Authenticated persistent in-app notifications."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


class PreferenceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_enabled: StrictBool


@router.get("")
def list_notifications(offset: int = Query(0, ge=0, le=10000), limit: int = Query(25, ge=1, le=100),
                       username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return notification_service.notice_page(db, username, offset, limit)


@router.put("/preferences")
def set_preferences(body: PreferenceBody, username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return {"work_enabled": notification_service.set_work_enabled(db, username, body.work_enabled)}
    except LookupError as exc:
        db.rollback()
        raise HTTPException(404, "Account not found") from exc


@router.post("/{identity}/read")
def mark_notification_read(identity: str, username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return notification_service.mark_read(db, username, identity)
    except LookupError as exc:
        raise HTTPException(404, "Notification not found") from exc
