"""Private endpoints Saker Code uses to share Saker's memory. Signed with SAKER_INTERNAL_TOKEN."""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.database import get_db
from app.models import User
from app.services import agent_memory

router = APIRouter(prefix="/internal/memory", tags=["internal"])


def _expected_token() -> str:
    return settings.saker_internal_token or ""


def _check(token: str | None) -> None:
    expected = _expected_token()
    if not expected or not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Not allowed")


def _username(db: Session, email: str) -> str:
    user = db.query(User).filter(User.email == email.strip().lower()).first()
    if not user or not user.email_verified:
        raise HTTPException(status_code=404, detail="No Saker account for this email")
    return user.username


class Remember(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    fact: str = Field(min_length=1, max_length=500)


class Forget(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    about: str = Field(min_length=1, max_length=200)


@router.get("")
def memory_for(email: str, db: Session = Depends(get_db), x_saker_internal_token: str | None = Header(default=None)):
    _check(x_saker_internal_token)
    username = _username(db, email)
    on = agent_memory.enabled(db, username)
    return {"enabled": on, "prompt": agent_memory.prompt(db, username) if on else "",
            "items": [i["text"] for i in agent_memory.items(db, username)] if on else []}


@router.post("/remember")
def remember(body: Remember, db: Session = Depends(get_db), x_saker_internal_token: str | None = Header(default=None)):
    _check(x_saker_internal_token)
    username = _username(db, body.email)
    if not agent_memory.enabled(db, username):
        return {"ok": False, "message": "Memory is turned off in Saker's settings."}
    try:
        saved = agent_memory.add(db, username, body.fact)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "text": saved["text"]}


@router.post("/forget")
def forget(body: Forget, db: Session = Depends(get_db), x_saker_internal_token: str | None = Header(default=None)):
    _check(x_saker_internal_token)
    username = _username(db, body.email)
    return {"ok": True, "forgotten": agent_memory.forget_matching(db, username, body.about)}
