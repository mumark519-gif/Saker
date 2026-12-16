from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.services import preference_service

router = APIRouter(prefix="/preferences", tags=["preferences"])


class PreferenceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    custom_instructions: str = Field(default="", max_length=preference_service.MAX_CUSTOM_INSTRUCTIONS)
    reply_language: str | None = Field(default=None, max_length=40)


@router.get("")
def read_preferences(username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return preference_service.get_preferences(db, username)


@router.put("")
def write_preferences(
    body: PreferenceBody,
    username: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return preference_service.set_custom_instructions(db, username, body.custom_instructions, body.reply_language)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(404, "Account not found") from exc
    except preference_service.PreferenceError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc


class Retention(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: int | None = None


@router.get("/retention")
def get_retention(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    from app.services import retention

    return {"days": retention.get_days(db, current_user), "choices": list(retention.CHOICES)}


@router.put("/retention")
def set_retention(body: Retention, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    from app.services import retention

    try:
        return {"days": retention.set_days(db, current_user, body.days)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
