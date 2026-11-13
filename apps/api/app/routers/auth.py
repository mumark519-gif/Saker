from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import SESSION_COOKIE, get_current_user
from app.models import AuthToken, SessionToken, Subscription, User
from app.schemas import (
    LoginRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    RegisterRequest,
    UserOut,
    VerifyEmailRequest,
)
from app.security import hash_password, hash_token, new_token, session_expiry, verify_password
from app.services.audit import audit

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=SESSION_COOKIE,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


@router.post("/register", response_model=UserOut)
def register(body: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    email = body.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(email=email, password_hash=hash_password(body.password), name=body.name or email.split("@")[0])
    db.add(user)
    db.flush()
    db.add(Subscription(user_id=user.id, plan=user.plan, provider="none", status="active"))
    verify_raw = new_token()
    db.add(
        AuthToken(
            user_id=user.id,
            purpose="verify",
            token_hash=hash_token(verify_raw),
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        )
    )
    raw = new_token()
    csrf = new_token(16)
    db.add(
        SessionToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            csrf_token=csrf,
            expires_at=session_expiry(),
        )
    )
    audit(db, action="auth.register", user_id=user.id, ip=request.client.host if request.client else None)
    db.commit()
    db.refresh(user)
    from app.services.credits import ensure_wallet

    ensure_wallet(db, user)
    _set_session_cookie(response, raw)
    response.headers["X-CSRF-Token"] = csrf
    # Email delivery is optional; token returned only in non-production for local verify testing.
    if not get_settings().is_production:
        response.headers["X-Verify-Token"] = verify_raw
    return user


@router.post("/login", response_model=UserOut)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    user = db.query(User).filter(User.email == body.email.lower().strip()).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    raw = new_token()
    csrf = new_token(16)
    db.add(
        SessionToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            csrf_token=csrf,
            expires_at=session_expiry(),
        )
    )
    audit(db, action="auth.login", user_id=user.id, ip=request.client.host if request.client else None)
    db.commit()
    _set_session_cookie(response, raw)
    response.headers["X-CSRF-Token"] = csrf
    return user


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = getattr(request.state, "session_row", None)
    if row:
        row.revoked = True
        audit(db, action="auth.logout", user_id=user.id)
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.get("/csrf")
def csrf(request: Request, user: User = Depends(get_current_user)) -> dict:
    row = getattr(request.state, "session_row", None)
    return {"csrf_token": row.csrf_token if row else ""}


@router.post("/verify-email")
def verify_email(body: VerifyEmailRequest, db: Session = Depends(get_db)) -> dict:
    row = (
        db.query(AuthToken)
        .filter(AuthToken.token_hash == hash_token(body.token), AuthToken.purpose == "verify", AuthToken.used.is_(False))
        .first()
    )
    if not row or row.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Invalid or expired token")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status_code=400, detail="User missing")
    user.email_verified = True
    row.used = True
    db.commit()
    return {"ok": True}


@router.post("/password-reset/request")
def password_reset_request(body: PasswordResetRequest, response: Response, db: Session = Depends(get_db)) -> dict:
    user = db.query(User).filter(User.email == body.email.lower().strip()).first()
    # Always return ok to avoid account enumeration
    if user:
        raw = new_token()
        db.add(
            AuthToken(
                user_id=user.id,
                purpose="reset",
                token_hash=hash_token(raw),
                expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
            )
        )
        db.commit()
        if not get_settings().is_production:
            response.headers["X-Reset-Token"] = raw
    return {"ok": True, "email_delivery": "configured" if get_settings().smtp_host else "not_configured"}


@router.post("/password-reset/confirm")
def password_reset_confirm(body: PasswordResetConfirm, db: Session = Depends(get_db)) -> dict:
    row = (
        db.query(AuthToken)
        .filter(AuthToken.token_hash == hash_token(body.token), AuthToken.purpose == "reset", AuthToken.used.is_(False))
        .first()
    )
    if not row or row.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Invalid or expired token")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status_code=400, detail="User missing")
    user.password_hash = hash_password(body.new_password)
    row.used = True
    db.query(SessionToken).filter(SessionToken.user_id == user.id).update({"revoked": True})
    db.commit()
    return {"ok": True}
