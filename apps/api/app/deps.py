from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import SessionToken, User
from app.security import constant_time_eq, hash_token

SESSION_COOKIE = "kernel_session"


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    kernel_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    x_csrf_token: str | None = Header(default=None),
) -> User:
    if not kernel_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    row = (
        db.query(SessionToken)
        .filter(SessionToken.token_hash == hash_token(kernel_session), SessionToken.revoked.is_(False))
        .first()
    )
    if not row or row.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")
    if request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
        if not x_csrf_token or not constant_time_eq(x_csrf_token, row.csrf_token):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User missing")
    request.state.session_row = row
    return user


def get_optional_user(
    db: Session = Depends(get_db),
    kernel_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> User | None:
    if not kernel_session:
        return None
    row = (
        db.query(SessionToken)
        .filter(SessionToken.token_hash == hash_token(kernel_session), SessionToken.revoked.is_(False))
        .first()
    )
    if not row:
        return None
    return db.get(User, row.user_id)


def owned_project(db: Session, user: User, project_id: uuid.UUID):
    from app.models import Project

    project = db.get(Project, project_id)
    if not project or project.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def user_from_session_token(db: Session, raw_token: str | None) -> User | None:
    """Resolve a user from the raw session cookie value (WebSocket / non-Depends paths)."""
    if not raw_token:
        return None
    row = (
        db.query(SessionToken)
        .filter(SessionToken.token_hash == hash_token(raw_token), SessionToken.revoked.is_(False))
        .first()
    )
    if not row:
        return None
    exp = row.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        return None
    return db.get(User, row.user_id)
