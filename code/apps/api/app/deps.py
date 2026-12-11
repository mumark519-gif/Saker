from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import SessionToken, User
from app.security import constant_time_eq, hash_token

SESSION_COOKIE = "saker_session"


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization[:7].lower() == "bearer ":
        return authorization[7:].strip() or None
    return None


def get_current_user(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    saker_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    x_csrf_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> User:
    # The desktop app sends its session as a bearer token. Bearer tokens aren't sent
    # automatically by browsers, so CSRF doesn't apply to them.
    bearer = _bearer(authorization)
    if bearer:
        saker_session = bearer
    if not saker_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    row = (
        db.query(SessionToken)
        .filter(SessionToken.token_hash == hash_token(saker_session), SessionToken.revoked.is_(False))
        .first()
    )
    if not row or row.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")
    if request.method.upper() not in {"GET", "HEAD", "OPTIONS"} and not bearer:
        if not x_csrf_token or not constant_time_eq(x_csrf_token, row.csrf_token):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User missing")
    request.state.session_row = row
    _keep_signed_in(db, row, response, request, saker_session if not bearer else None)
    from app.services import org_security
    from app.services.complimentary import apply as apply_complimentary

    org_security.enforce(db, user, request)
    return apply_complimentary(db, user)


def _keep_signed_in(db: Session, row: SessionToken, response: Response, request: Request, cookie_token: str | None) -> None:
    """Like Claude: a sign-in lasts 30 days from the last time you used Saker Code.
    The expiry moves forward at most once a day, and the browser cookie with it."""
    from app.security import session_expiry

    fresh = session_expiry()
    current = row.expires_at.replace(tzinfo=timezone.utc)
    if fresh - current < timedelta(days=1):
        return
    row.expires_at = fresh
    db.commit()
    if cookie_token:
        from app.routers.auth import _set_session_cookie

        _set_session_cookie(response, cookie_token, request)


def get_optional_user(
    db: Session = Depends(get_db),
    saker_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    authorization: str | None = Header(default=None),
) -> User | None:
    saker_session = _bearer(authorization) or saker_session
    if not saker_session:
        return None
    row = (
        db.query(SessionToken)
        .filter(SessionToken.token_hash == hash_token(saker_session), SessionToken.revoked.is_(False))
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


WS_BEARER_PROTOCOL = "saker.bearer"


def websocket_session(websocket) -> tuple[str | None, str | None]:
    """(session token, subprotocol to accept). Web uses the cookie; the desktop app can't send
    cookies cross-site, so it offers the token as a WebSocket subprotocol: ["saker.bearer", token]."""
    offered = [p.strip() for p in (websocket.headers.get("sec-websocket-protocol") or "").split(",") if p.strip()]
    if WS_BEARER_PROTOCOL in offered:
        index = offered.index(WS_BEARER_PROTOCOL)
        if index + 1 < len(offered):
            return offered[index + 1], WS_BEARER_PROTOCOL
    return websocket.cookies.get(SESSION_COOKIE), None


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
