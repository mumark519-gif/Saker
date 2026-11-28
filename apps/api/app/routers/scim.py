from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import PlanTier, SessionToken, Subscription, User
from app.security import hash_password, new_token
from app.services.credits import ensure_wallet

router = APIRouter(prefix="/scim/v2", tags=["scim"])


def _authorize(scim_authorization: str | None) -> None:
    settings = get_settings()
    if not settings.scim_bearer_token:
        raise HTTPException(status_code=503, detail="SCIM is not configured")
    if scim_authorization != f"Bearer {settings.scim_bearer_token}":
        raise HTTPException(status_code=401, detail="Invalid SCIM bearer token")


class ScimUserCreate(BaseModel):
    userName: str = Field(min_length=3, max_length=320)
    displayName: str = ""
    active: bool = True


def _scim_user(user: User) -> dict:
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
        "id": str(user.id),
        "userName": user.email,
        "displayName": user.name,
        "active": not getattr(user, "disabled", False),
        "meta": {"resourceType": "User"},
    }


@router.get("/Users")
def list_users(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> dict:
    _authorize(authorization)
    users = db.query(User).order_by(User.created_at.desc()).all()
    resources = [_scim_user(u) for u in users]
    return {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
        "totalResults": len(resources),
        "Resources": resources,
    }


@router.post("/Users")
def create_user(
    body: ScimUserCreate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> dict:
    _authorize(authorization)
    email = body.userName.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="User already exists")
    user = User(
        email=email,
        name=body.displayName or email.split("@")[0],
        password_hash=hash_password(new_token(32)),
        email_verified=True,
        plan=PlanTier.enterprise,
    )
    db.add(user)
    db.flush()
    db.add(Subscription(user_id=user.id, plan=user.plan, provider="scim", status="active"))
    ensure_wallet(db, user)
    db.commit()
    db.refresh(user)
    return _scim_user(user)


@router.patch("/Users/{user_id}")
def patch_user(
    user_id: uuid.UUID,
    body: dict,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> dict:
    _authorize(authorization)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    operations = body.get("Operations") or []
    for operation in operations:
        path = str(operation.get("path") or "")
        value = operation.get("value")
        if path.lower() in {"displayname", "name"}:
            if isinstance(value, dict):
                value = value.get("formatted") or value.get("givenName")
            if value:
                user.name = str(value)[:120]
        if path.lower() == "active" and isinstance(value, bool) and not value:
            db.query(SessionToken).filter(SessionToken.user_id == user.id).update({"revoked": True})
    db.commit()
    db.refresh(user)
    return _scim_user(user)


@router.delete("/Users/{user_id}")
def delete_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> dict:
    _authorize(authorization)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    db.delete(user)
    db.commit()
    return {"ok": True}
