"""Bring your own model provider key. Keys go in; only the last four characters come out."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.services import provider_keys

router = APIRouter(prefix="/api/provider-keys", tags=["provider-keys"])


class KeyBody(BaseModel):
    key: str = Field(min_length=1, max_length=400)


@router.get("")
def list_keys(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return {"keys": provider_keys.list_keys(db, user.id)}


@router.put("/{provider}")
def save_key(provider: str, body: KeyBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    try:
        provider_keys.save_key(db, user.id, provider, body.key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"keys": provider_keys.list_keys(db, user.id)}


@router.delete("/{provider}")
def delete_key(provider: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    if provider not in provider_keys.PROVIDERS:
        raise HTTPException(404, "Unknown provider.")
    provider_keys.delete_key(db, user.id, provider)
    return {"keys": provider_keys.list_keys(db, user.id)}
