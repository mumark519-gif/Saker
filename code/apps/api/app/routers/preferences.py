from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User, UserPreference

router = APIRouter(prefix="/api/preferences", tags=["preferences"])


class PrefsBody(BaseModel):
    data: dict = Field(default_factory=dict)


@router.get("")
def get_prefs(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    row = db.query(UserPreference).filter(UserPreference.user_id == user.id).one_or_none()
    return {"data": (row.data if row else {})}


@router.put("")
def put_prefs(body: PrefsBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    row = db.query(UserPreference).filter(UserPreference.user_id == user.id).one_or_none()
    if not row:
        row = UserPreference(user_id=user.id, data=body.data or {})
        db.add(row)
    else:
        merged = dict(row.data or {})
        merged.update(body.data or {})
        row.data = merged
    db.commit()
    db.refresh(row)
    return {"data": row.data}
