from __future__ import annotations

import uuid
import hashlib
import hmac
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import SESSION_COOKIE, get_current_user
from app.models import AuthToken, SessionToken, Subscription, User
from app.schemas import (
    LoginRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    UserOut,
    VerifyEmailRequest,
)
from app.security import hash_password, hash_token, new_token, session_expiry, verify_password
from app.services.audit import audit
from app.services.email import send_email, smtp_configured

router = APIRouter(prefix="/api/auth", tags=["auth"])

_OIDC_STATES: dict[str, float] = {}


def _oidc_state() -> str:
    nonce = new_token(12)
    ts = int(time.time())
    payload = f"{nonce}:{ts}"
    signature = hmac.new(get_settings().app_secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    state = f"{payload}:{signature}"
    _OIDC_STATES[state] = time.time()
    return state


def _verify_oidc_state(state: str) -> None:
    parts = state.split(":")
    if len(parts) != 3:
        raise HTTPException(status_code=400, detail="Invalid OIDC state")
    nonce, ts_text, sig = parts
    try:
        ts = int(ts_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid OIDC state") from exc
    if time.time() - ts > 600:
        raise HTTPException(status_code=400, detail="OIDC state expired")
    payload = f"{nonce}:{ts_text}"
    expected = hmac.new(get_settings().app_secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, expected) or state not in _OIDC_STATES:
        raise HTTPException(status_code=400, detail="OIDC state mismatch")
    del _OIDC_STATES[state]


DESKTOP_CLIENT = "desktop"


def _set_session_cookie(response: Response, raw_token: str, request: Request | None = None) -> None:
    """Web: an HttpOnly cookie. Desktop app: the token in a header too, because a desktop webview
    (tauri://localhost) can't rely on third-party cookies; it then sends Authorization: Bearer."""
    settings = get_settings()
    if request is not None and request.headers.get("X-Saker-Client") == DESKTOP_CLIENT:
        response.headers["X-Session-Token"] = raw_token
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
    _set_session_cookie(response, raw, request)
    response.headers["X-CSRF-Token"] = csrf
    # Email delivery is optional; token returned only in non-production for local verify testing.
    if not get_settings().is_production:
        response.headers["X-Verify-Token"] = verify_raw
    else:
        try:
            verify_url = f"{get_settings().app_base_url}/verify-email?token={verify_raw}"
            from app.services import saker_email
            from app.services.email import send_designed

            send_designed(to=email, email=saker_email.verify_email(verify_url, email))
        except Exception as exc:  # noqa: BLE001
            audit(db, action="email.verify_failed", user_id=user.id, meta={"error": str(exc)})
            db.commit()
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
    _set_session_cookie(response, raw, request)
    response.headers["X-CSRF-Token"] = csrf
    return user


class HandoffRequest(BaseModel):
    token: str


@router.post("/handoff", response_model=UserOut)
def handoff_exchange(body: HandoffRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    """Finish a sign-in that started in Saker Work. Creates the Code account on first visit."""
    from app.services import handoff

    settings = get_settings()
    try:
        claims = handoff.verify(settings.saker_internal_token, body.token, audience="saker-code")
    except handoff.HandoffError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    email = str(claims["email"])
    user = db.query(User).filter(User.email == email).first()
    created = False
    if not user:
        user = User(
            email=email,
            name=str(claims.get("name") or email.split("@")[0])[:120],
            password_hash=hash_password(new_token(32)),
            email_verified=True,
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            # Saker Work made this account a moment earlier (it asks for the person's plan as soon as they sign in).
            # Nothing else is pending in this request yet, so carry on with the account that exists.
            db.rollback()
            user = db.query(User).filter(User.email == email).first()
            if user is None:
                raise
        else:
            created = True
            db.add(Subscription(user_id=user.id, plan=user.plan, provider="none", status="active"))
    if not created:
        if not user.email_verified:
            user.email_verified = True
        # Saker Work now sends the person's first name from Google or GitHub. Replace a name that was only ever
        # their username (lowercase, no spaces), never one they chose themselves.
        sent = str(claims.get("name") or "").strip()[:120]
        current = (user.name or "").strip()
        if sent and sent != current and (not current or (current == current.lower() and " " not in current)):
            user.name = sent
    # Each link works once.
    nonce = handoff.nonce_hash(claims)
    if db.query(AuthToken).filter(AuthToken.token_hash == nonce).first():
        db.rollback()
        raise HTTPException(status_code=400, detail="This sign-in link was already used. Sign in again.")
    db.add(
        AuthToken(
            user_id=user.id,
            purpose="handoff",
            token_hash=nonce,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=handoff.TTL_SECONDS),
            used=True,
        )
    )
    raw = new_token()
    csrf = new_token(16)
    db.add(SessionToken(user_id=user.id, token_hash=hash_token(raw), csrf_token=csrf, expires_at=session_expiry()))
    audit(db, action="auth.handoff_in", user_id=user.id, ip=request.client.host if request.client else None)
    db.commit()
    db.refresh(user)
    from app.services.credits import ensure_wallet

    ensure_wallet(db, user)
    _set_session_cookie(response, raw, request)
    response.headers["X-CSRF-Token"] = csrf
    return user


@router.post("/handoff/work")
def handoff_to_work(user: User = Depends(get_current_user)) -> dict:
    """A one-time link that opens Saker Work already signed in as this person."""
    from app.services import handoff

    settings = get_settings()
    if not settings.saker_work_url or not settings.saker_internal_token:
        raise HTTPException(status_code=503, detail="Shared sign-in isn't configured.")
    token = handoff.issue(settings.saker_internal_token, audience="saker-work", email=user.email, name=user.name)
    return {"url": f"{settings.saker_work_url.rstrip('/')}/#/handoff?token={token}"}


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
        if smtp_configured():
            try:
                reset_url = f"{get_settings().app_base_url}/reset-password?token={raw}"
                from app.services import saker_email
                from app.services.email import send_designed

                send_designed(to=user.email, email=saker_email.reset_password(reset_url))
            except Exception as exc:  # noqa: BLE001
                audit(db, action="email.reset_failed", user_id=user.id, meta={"error": str(exc)})
                db.commit()
        if not get_settings().is_production:
            response.headers["X-Reset-Token"] = raw
    return {"ok": True, "email_delivery": "configured" if smtp_configured() else "not_configured"}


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


@router.get("/oidc/login")
async def oidc_login() -> dict:
    settings = get_settings()
    if not (settings.oidc_issuer and settings.oidc_client_id and settings.oidc_redirect_uri):
        raise HTTPException(status_code=503, detail="OIDC SSO is not configured")
    import httpx

    async with httpx.AsyncClient(timeout=20) as client:
        discovery = await client.get(settings.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration")
    if discovery.status_code >= 400:
        raise HTTPException(status_code=502, detail="OIDC discovery failed")
    authorization_endpoint = discovery.json().get("authorization_endpoint")
    if not authorization_endpoint:
        raise HTTPException(status_code=502, detail="OIDC authorization endpoint missing")
    nonce = new_token(12)
    state = _oidc_state()
    return {
        "authorize_url": (
            f"{authorization_endpoint}?client_id={settings.oidc_client_id}"
            f"&redirect_uri={settings.oidc_redirect_uri}"
            f"&response_type=code&scope=openid%20profile%20email&state={state}&nonce={nonce}"
        )
    }


@router.get("/oidc/callback")
async def oidc_callback(
    code: str,
    state: str,
    response: Response,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    settings = get_settings()
    _verify_oidc_state(state)
    if not (settings.oidc_issuer and settings.oidc_client_id and settings.oidc_client_secret):
        raise HTTPException(status_code=503, detail="OIDC SSO is not configured")
    import httpx

    async with httpx.AsyncClient(timeout=30) as client:
        discovery = await client.get(settings.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration")
        if discovery.status_code >= 400:
            raise HTTPException(status_code=502, detail="OIDC discovery failed")
        metadata = discovery.json()
        token_resp = await client.post(
            metadata["token_endpoint"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.oidc_redirect_uri,
                "client_id": settings.oidc_client_id,
                "client_secret": settings.oidc_client_secret,
            },
        )
        if token_resp.status_code >= 400:
            raise HTTPException(status_code=400, detail="OIDC token exchange failed")
        tokens = token_resp.json()
        userinfo_resp = await client.get(
            metadata["userinfo_endpoint"],
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        if userinfo_resp.status_code >= 400:
            raise HTTPException(status_code=400, detail="OIDC userinfo failed")
        claims = userinfo_resp.json()
    email = str(claims.get("email") or "").lower().strip()
    if not email:
        raise HTTPException(status_code=400, detail="OIDC provider did not return email")
    user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(
            email=email,
            name=str(claims.get("name") or email.split("@")[0]),
            password_hash=hash_password(new_token(32)),
            email_verified=bool(claims.get("email_verified", False)),
        )
        db.add(user)
        db.flush()
        db.add(Subscription(user_id=user.id, plan=user.plan, provider="oidc", status="active"))
        ensure = __import__("app.services.credits", fromlist=["ensure_wallet"]).ensure_wallet
        ensure(db, user)
    raw = new_token()
    csrf = new_token(16)
    db.add(SessionToken(user_id=user.id, token_hash=hash_token(raw), csrf_token=csrf, expires_at=session_expiry()))
    db.commit()
    _set_session_cookie(response, raw)
    response.headers["X-CSRF-Token"] = csrf
    return RedirectResponse(f"{settings.app_base_url}/app")


@router.put("/profile", response_model=UserOut)
def update_profile(
    body: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> User:
    user.name = body.name.strip()
    db.commit()
    db.refresh(user)
    return user


@router.post("/password-change")
def change_password(
    body: PasswordChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    db.query(SessionToken).filter(SessionToken.user_id == user.id).update({"revoked": True})
    row = getattr(request.state, "session_row", None)
    audit(db, action="auth.password_changed", user_id=user.id)
    db.commit()
    if row:
        row.revoked = True
        db.commit()
    return {"ok": True}


@router.get("/sessions")
def list_sessions(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    current = getattr(request.state, "session_row", None)
    rows = (
        db.query(SessionToken)
        .filter(SessionToken.user_id == user.id)
        .order_by(SessionToken.created_at.desc())
        .all()
    )
    return {
        "sessions": [
            {
                "id": str(row.id),
                "current": bool(current and current.id == row.id),
                "expires_at": row.expires_at.isoformat(),
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "revoked": row.revoked,
            }
            for row in rows
        ]
    }


@router.post("/sessions/{session_id}/revoke")
def revoke_session(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = db.query(SessionToken).filter(
        SessionToken.id == session_id,
        SessionToken.user_id == user.id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")
    row.revoked = True
    db.commit()
    return {"ok": True}


# ---- Your data ---------------------------------------------------------------------------------


class DeleteAccountBody(BaseModel):
    confirm_email: str


@router.get("/export")
def export_my_data(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Download everything Saker Code holds about you, as JSON (no keys or tokens)."""
    import json as _json

    from fastapi.responses import Response as _Response

    from app.services.account import export_user

    audit(db, action="account.exported", user_id=user.id)
    db.commit()
    return _Response(
        content=_json.dumps(export_user(db, user), ensure_ascii=False, indent=2, default=str),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="saker-code-export.json"'},
    )


@router.delete("/me")
def delete_my_account(
    body: DeleteAccountBody,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Permanently delete your Saker Code account and data. Type your email to confirm."""
    from app.services import payments
    from app.services.account import delete_user

    if body.confirm_email.strip().lower() != user.email.lower():
        raise HTTPException(status_code=400, detail="Type your account email exactly to confirm.")
    try:
        delete_user(db, user)
    except payments.BillingError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="We couldn't stop your subscription, so nothing was deleted. Try again or contact support.") from exc
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}
