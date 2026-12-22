"""Sign in with a code sent by email, like Claude: no password needed.

- A 6-digit code, valid for 10 minutes, works once. At most 5 codes per address an hour.
- Asking again doesn't cancel the code already on its way: email can arrive late or out of order, so any code
  from the last 10 minutes still works, and signing in with one uses them all up.
- Only a keyed hash of the code is stored (in verification_tokens, purpose "login_code", keyed to the address).
- Each wrong try counts against the latest code (the row's ``used`` goes -1, -2, …); after 5 no code for the address
  works until a new one is sent.
- The first sign-in with a new address creates the account (with that address already verified). Accounts with
  two-step verification still need it after the code.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import User, VerificationToken

PURPOSE = "login_code"
MINUTES = 10
PER_HOUR = 5
TRIES = 5
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


class CodeError(ValueError):
    """Safe to show."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _key(email: str) -> str:
    return f"email:{email}"


def _digest(email: str, code: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


def normal(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL.match(email) or len(email) > 254:
        raise CodeError("Enter a valid email address.")
    return email


def _user(db: Session, email: str) -> User | None:
    return db.query(User).filter(func.lower(User.email) == email).first()


def request_code(db: Session, email: str) -> dict:
    """Email a sign-in code. Says the same thing whether or not an account exists."""
    from app.services import saker_email
    from app.services.security_service import send_designed

    email = normal(email)
    since = _now() - timedelta(hours=1)
    recent = (db.query(VerificationToken).filter(VerificationToken.username == _key(email), VerificationToken.purpose == PURPOSE,
                                                 VerificationToken.created_at >= since.replace(tzinfo=None)).count())
    if recent >= PER_HOUR:
        raise CodeError("Too many codes for this address. Wait a little, then try again.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    # Earlier codes keep working until they expire: the first email can arrive after the second.
    db.add(VerificationToken(id=secrets.token_hex(16), username=_key(email), token_hash=_digest(email, code) + secrets.token_hex(4),
                             purpose=PURPOSE, expires_at=_now() + timedelta(minutes=MINUTES), used=0, created_at=_now()))
    db.commit()
    new_account = _user(db, email) is None
    try:
        delivered = bool(send_designed(email, saker_email.sign_in_code(code, new_account=new_account)))
    except Exception:  # noqa: BLE001 - say so; the person can try again
        delivered = False
    response = {"sent": True, "delivery": "email" if delivered else "smtp_not_configured"}
    if settings.env != "production":
        response["code"] = code  # development and tests only
    return response


def _username_for(db: Session, email: str) -> str:
    base = re.sub(r"[^a-z0-9_]+", "", email.split("@")[0].lower())[:24] or "saker"
    if len(base) < 3:
        base = f"{base}user"
    name = base
    while db.query(User).filter(User.username == name).first():
        name = f"{base}{secrets.randbelow(10_000)}"
    return name


def verify_code(db: Session, email: str, code: str, *, user_agent: str | None = None, ip_address: str | None = None) -> dict:
    """Check the code. Returns a sign-in (or the two-step challenge), creating the account on first use."""
    from app.services.auth_service import issue_session

    email = normal(email)
    code = re.sub(r"\D", "", code or "")
    if len(code) != 6:
        raise CodeError("Enter the 6-digit code from the email.")
    rows = [r for r in (db.query(VerificationToken)
                        .filter(VerificationToken.username == _key(email), VerificationToken.purpose == PURPOSE,
                                VerificationToken.used <= 0)
                        .order_by(VerificationToken.created_at.desc()).all())
            if _aware(r.expires_at) >= _now()]
    newest = rows[0] if rows else None
    if newest is None or newest.used <= -TRIES:
        raise CodeError("That code has expired. Ask for a new one.")
    digest = _digest(email, code)
    if not any(hmac.compare_digest(r.token_hash[:64], digest) for r in rows):
        newest.used = (newest.used or 0) - 1
        db.commit()
        left = TRIES + newest.used
        raise CodeError("That code isn't right." + (f" {left} tries left." if left > 0 else " Ask for a new code."))
    for r in rows:  # signed in: every code sent for this address is used up
        r.used = 1
    user = _user(db, email)
    created = False
    if user is None:
        from app.auth import hash_password
        from app.enterprise.commercial import ensure_personal_organization

        user = User(username=_username_for(db, email), email=email, password=hash_password(secrets.token_urlsafe(32)),
                    email_verified=1)
        db.add(user)
        db.commit()
        ensure_personal_organization(db, str(user.username))
        created = True
    elif not user.email_verified:
        user.email_verified = 1  # the code proves they own the address
    db.commit()
    if bool(user.mfa_required):
        from app.services.security_service import token_record

        return {"mfa_required": True, "mfa_challenge": token_record(db, str(user.username), "mfa_login", hours=5 / 60)}
    session = issue_session(db, str(user.username), user_agent=user_agent, ip_address=ip_address)
    return {**session, "new_account": created}
