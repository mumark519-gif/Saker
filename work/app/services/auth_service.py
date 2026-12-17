from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, cast
from uuid import uuid4

from sqlalchemy.orm import Session

from app.auth import (
    create_access_token,
    hash_password,
    needs_password_migration,
    verify_password,
)
from app.core.config import settings
from app.models import AuditLogRecord, AuthSession
from app.models import User as UserModel
from app.services.password_policy import validate_password


def _device_name(user_agent: str | None) -> str:
    """'Chrome on Windows' from a browser's user agent, for the new sign-in email."""
    agent = user_agent or ""
    browser = next((name for key, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                                           ("Chrome/", "Chrome"), ("Safari/", "Safari")) if key in agent), "")
    system = next((name for key, name in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"),
                                          ("iPad", "iPad"), ("Mac OS X", "Mac"), ("Linux", "Linux")) if key in agent), "")
    if "Saker" in agent:
        browser = "Saker app"
    return " on ".join(part for part in (browser, system) if part) or ("Unknown device" if agent else "")

def issue_session(
    db: Session,
    username: str,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> dict[str, str]:
    """Create a revocable access-token session after all factors pass."""
    normalized_agent = (user_agent or "")[:500] or None
    normalized_ip = (ip_address or "")[:64] or None
    prior_sessions = db.query(AuthSession).filter(AuthSession.username == username).all()
    familiar = any(
        row.user_agent == normalized_agent
        if normalized_agent
        else bool(normalized_ip and row.ip_address == normalized_ip)
        for row in prior_sessions
    )
    new_environment = bool(prior_sessions) and not familiar
    jti = uuid4().hex
    token = create_access_token({"sub": username, "jti": jti})
    db.add(
        AuthSession(
            id=jti,
            username=username,
            user_agent=normalized_agent,
            ip_address=normalized_ip,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
            created_at=datetime.now(timezone.utc),
        )
    )
    if new_environment:
        user = db.query(UserModel).filter(UserModel.username == username).first()
        notified = False
        if user and user.email:
            try:
                from app.services import saker_email
                from app.services.security_service import send_designed

                notified = bool(send_designed(str(user.email), saker_email.new_sign_in(
                    f"{settings.public_base_url.rstrip('/')}/#/settings/security",
                    when=datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC"),
                    device=_device_name(user_agent), place=ip_address or "")))
            except Exception:
                notified = False
        db.add(
            AuditLogRecord(
                username=username,
                event="auth.new_environment_detected",
                details={"session_id": jti, "notification_sent": notified},
            )
        )
    db.commit()
    return {"access_token": token, "token_type": "bearer"}


def renew_session(
    db: Session,
    token: str,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> dict[str, str] | None:
    """Swap a still-valid sign-in for a fresh one, so people who keep using Saker never
    have to sign in again. The old session is revoked; API keys are not renewed."""
    from app.auth import ALGORITHM, jwt

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except Exception:
        return None
    username, jti = payload.get("sub"), payload.get("jti")
    if not username or not jti:
        return None
    current = (
        db.query(AuthSession)
        .filter(AuthSession.id == str(jti), AuthSession.username == str(username), AuthSession.revoked == 0)
        .first()
    )
    if not current:
        return None
    # Keep the device details from the original sign-in so renewing never looks like a new device.
    fresh = issue_session(
        db,
        str(username),
        user_agent=current.user_agent or user_agent,
        ip_address=current.ip_address or ip_address,
    )
    current.revoked = 1
    db.commit()
    return fresh


logger = logging.getLogger(__name__)


def register(
    user: Any,
    db: Session,
) -> dict[str, Any]:

    existing_user = db.query(UserModel).filter(UserModel.username == user.username).first()

    if existing_user:
        return {"error": "User already exists"}

    username = str(user.username)
    raw_email = getattr(user, "email", None)
    email = str(raw_email).strip() if raw_email is not None else ""
    if email.lower() in {"", "none", "null"}:
        email = None
    password = str(user.password)

    if settings.APP_ENV != "testing":
        validate_password(password, username=username, email=email or "")

    new_user = UserModel(
        username=username,
        email=email,
        password=hash_password(password),
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    # Every account starts with an isolated personal workspace.
    from app.enterprise.commercial import (
        ensure_personal_organization,
    )

    ensure_personal_organization(db, username)
    from app.services import saker_email
    from app.services.security_service import send_designed, token_record

    verification_token = token_record(db, username, "email_verification", 48)
    verification_link = f"{settings.public_base_url}/verify-email?token={verification_token}"
    try:
        delivered = bool(email and send_designed(email, saker_email.verify_email(verification_link, email)))
    except Exception:  # noqa: BLE001 - the account exists; the person can ask for the email again
        logger.exception("Verification email failed to send")
        delivered = False
    response = {
        "message": "User registered successfully",
        "email_verification_required": True,
        "delivery": "email" if delivered else "smtp_not_configured",
    }
    if settings.env != "production":
        response["verification_token"] = verification_token
    return response


def login(
    form_data: Any, db: Session, *, user_agent: str | None = None, ip_address: str | None = None
) -> dict[str, Any]:

    username = str(form_data.username)
    password = str(form_data.password)

    user = db.query(UserModel).filter(UserModel.username == username).first()
    if user is None and "@" in username:
        # People can sign in with their email as well as their username.
        from sqlalchemy import func

        user = db.query(UserModel).filter(func.lower(UserModel.email) == username.strip().lower()).first()

    if not user:
        return {"error": "Invalid username or password"}
    username = str(user.username)

    # SQLAlchemy's ORM type stubs can expose mapped columns as
    # Column[str] to static analyzers. At runtime this is the
    # actual database value, so explicitly convert it to str.
    stored_password = cast(
        str,
        user.password,
    )

    try:
        valid_password = verify_password(
            password,
            stored_password,
        )
    except Exception:
        # Never allow malformed/unsupported password hashes to
        # crash the login endpoint with HTTP 500.
        valid_password = False

    if not valid_password:
        return {"error": "Invalid username or password"}

    if settings.env == "production" and not bool(user.email_verified):
        return {
            "error": "Email verification required",
            "email_verification_required": True,
        }

    # Transparently upgrade an old password hash after successful
    # authentication. This is important because the existing
    # database contains bcrypt hashes while the new system uses
    # the configured current hashing scheme.
    try:
        if needs_password_migration(
            stored_password,
        ):
            user.password = cast(
                Any,
                hash_password(password),
            )

            db.add(user)
            db.commit()
            db.refresh(user)

    except Exception:
        # Authentication has already succeeded. Migration failure
        # should not prevent the user from logging in.
        db.rollback()

    if bool(user.mfa_required):
        from app.services.security_service import token_record

        challenge = token_record(db, username, "mfa_login", hours=5 / 60)
        return {"mfa_required": True, "mfa_challenge": challenge}

    return issue_session(db, username, user_agent=user_agent, ip_address=ip_address)
