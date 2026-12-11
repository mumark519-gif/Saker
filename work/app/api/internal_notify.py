"""Saker Code tells Saker Work when a coding agent needs the person or finishes, so it reaches their phone like
Claude's Remote Control: a push notification (and WhatsApp or a text, if they turned that on). Signed with
SAKER_INTERNAL_TOKEN."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.internal_memory import _check, _username
from app.core.settings import settings
from app.database import get_db
from app.models import Notification

router = APIRouter(prefix="/internal/notify", tags=["internal"])
KINDS = {"code_needs_you", "code_done", "code_failed"}


class Notify(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    key: str = Field(min_length=3, max_length=200)
    kind: str = Field(pattern="^(code_needs_you|code_done|code_failed)$")
    title: str = Field(min_length=1, max_length=200)
    message: str = Field(default="", max_length=1000)
    path: str = Field(default="/app/agents", max_length=300, pattern="^/[A-Za-z0-9/_-]*$")


@router.post("")
def notify(body: Notify, db: Session = Depends(get_db), x_saker_internal_token: str | None = Header(default=None)):
    from app.services.notification_service import work_enabled

    _check(x_saker_internal_token)
    username = _username(db, body.email)
    if not work_enabled(db, username):
        return {"ok": False, "reason": "off"}
    identity = hashlib.sha256(f"{username}\0{body.key}".encode()).hexdigest()
    if db.get(Notification, identity) is not None:
        return {"ok": True, "duplicate": True}
    note = Notification(id=identity, username=username, event_key=body.key, kind=body.kind, work_job_id=None,
                        mission_id=None, title=body.title, message=body.message, created_at=datetime.now(timezone.utc))
    base = (settings.saker_code_public_url or "").rstrip("/")
    note._link = f"{base}{body.path}" if base else None  # where tapping the push opens (Saker Code)
    db.add(note)
    db.commit()
    return {"ok": True}
