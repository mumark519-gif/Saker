from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User, UserPreference
from app.services.environments import KEY as ENV_KEY, PROJECT_KEY as ENV_PROJECT_KEY, hide_from_preferences

router = APIRouter(prefix="/api/preferences", tags=["preferences"])


class PrefsBody(BaseModel):
    data: dict = Field(default_factory=dict)


@router.get("")
def get_prefs(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    from app.services.email import smtp_configured

    row = db.query(UserPreference).filter(UserPreference.user_id == user.id).one_or_none()
    # email_available: whether "email me when an agent finishes" can actually send anything on this server.
    return {"data": hide_from_preferences(row.data if row else {}), "email_available": smtp_configured()}


@router.put("")
def put_prefs(body: PrefsBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    # Environments are managed through their own endpoints (values stay on the server).
    incoming = {k: v for k, v in (body.data or {}).items() if k not in {ENV_KEY, ENV_PROJECT_KEY}}
    row = db.query(UserPreference).filter(UserPreference.user_id == user.id).one_or_none()
    if not row:
        row = UserPreference(user_id=user.id, data=incoming)
        db.add(row)
    else:
        merged = dict(row.data or {})
        merged.update(incoming)
        row.data = merged
    db.commit()
    db.refresh(row)
    return {"data": hide_from_preferences(row.data)}
