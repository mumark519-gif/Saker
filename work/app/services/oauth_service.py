"""Server-side Google/GitHub OAuth login with PKCE and one-time state."""

from __future__ import annotations

import base64
import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import uuid4

import requests
from fastapi import HTTPException
from sqlalchemy import update

from app.auth import hash_password
from app.core.settings import settings
from app.enterprise.commercial import ensure_personal_organization
from app.models import OAuthLoginState, SocialIdentity, User
from app.services.security_service import decrypt_secret, encrypt_secret, token_record

logger = logging.getLogger(__name__)

# One-time tickets that the browser trades for a session after Google or GitHub sign-in.
SESSION_TICKET = "oauth_session"
SIGNUP_TICKET = "oauth_signup"  # same, for an account this sign-in just created

PROVIDERS = {
    "google": {
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "profile": "https://openidconnect.googleapis.com/v1/userinfo",
        "scope": "openid email profile",
    },
    "github": {
        "authorize": "https://github.com/login/oauth/authorize",
        "token": "https://github.com/login/oauth/access_token",
        "profile": "https://api.github.com/user",
        "scope": "read:user user:email",
    },
}


def _credentials(provider: str) -> tuple[str, str]:
    # Values pasted into a dashboard often carry a stray space or newline.
    client_id = (getattr(settings, f"{provider}_oauth_client_id", None) or "").strip()
    secret = (getattr(settings, f"{provider}_oauth_client_secret", None) or "").strip()
    if provider not in PROVIDERS or not client_id or not secret:
        raise HTTPException(503, f"{provider.title()} sign-in is not configured")
    return client_id, secret


def callback_url(provider: str) -> str:
    return f"{settings.oauth_callback_base_url.rstrip('/')}/account/oauth/{provider}/callback"


def begin(db, provider: str, return_to: str = "/", *, link_username: str | None = None) -> str:
    client_id, _ = _credentials(provider)
    if not re.fullmatch(r"/[a-zA-Z0-9/_-]{0,120}", return_to) or return_to.startswith("//"):
        raise HTTPException(422, "return_to must be a local application path")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    db.add(
        OAuthLoginState(
            id=uuid4().hex,
            state_hash=hashlib.sha256(state.encode()).hexdigest(),
            provider=provider,
            link_username=link_username,
            verifier_encrypted=encrypt_secret(verifier),
            return_to=return_to,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
    )
    db.commit()
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": callback_url(provider),
            "response_type": "code",
            "scope": PROVIDERS[provider]["scope"],
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{PROVIDERS[provider]['authorize']}?{query}"


def _claim_state(db, provider: str, state: str) -> OAuthLoginState:
    digest = hashlib.sha256(state.encode()).hexdigest()
    now = datetime.now(timezone.utc)
    claimed = db.execute(
        update(OAuthLoginState)
        .where(
            OAuthLoginState.state_hash == digest,
            OAuthLoginState.provider == provider,
            OAuthLoginState.used == 0,
            OAuthLoginState.expires_at > now,
        )
        .values(used=1)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(400, "Invalid or expired OAuth state")
    db.commit()
    return db.query(OAuthLoginState).filter_by(state_hash=digest).one()


def _provider_error(response) -> str:
    """The provider's error code (never a secret), for the logs."""
    try:
        body = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    if isinstance(body, dict):
        code = body.get("error")
        if isinstance(code, dict):
            code = code.get("status") or code.get("message")
        return f"HTTP {response.status_code}: {code or ''} {body.get('error_description') or ''}".strip()
    return f"HTTP {response.status_code}"


def _json(response) -> dict:
    if response.status_code >= 400:
        logger.warning("OAuth provider request failed: %s", _provider_error(response))
        raise HTTPException(502, "OAuth provider request failed")
    value = response.json()
    if not isinstance(value, dict):
        raise HTTPException(502, "OAuth provider returned an invalid response")
    return value


def complete(db, provider: str, code: str, state: str, *, session=requests) -> tuple[str | None, str]:
    client_id, client_secret = _credentials(provider)
    row = _claim_state(db, provider, state)
    token_response = _json(
        session.post(
            PROVIDERS[provider]["token"],
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": callback_url(provider),
                "code_verifier": decrypt_secret(row.verifier_encrypted),
                "grant_type": "authorization_code",
            },
            headers={"Accept": "application/json"},
            timeout=15,
        )
    )
    token = token_response.get("access_token")
    if not token:
        logger.warning(
            "%s did not issue an access token: %s %s",
            provider,
            token_response.get("error") or "",
            token_response.get("error_description") or "",
        )
        raise HTTPException(502, "OAuth provider did not issue an access token")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": "Saker-AI"}
    profile = _json(session.get(PROVIDERS[provider]["profile"], headers=headers, timeout=15))
    subject, email, verified = (
        str(profile.get("sub") or profile.get("id") or ""),
        profile.get("email"),
        profile.get("email_verified"),
    )
    if provider == "github":
        emails = session.get("https://api.github.com/user/emails", headers=headers, timeout=15).json()
        match = next((item for item in emails if item.get("email") == email and item.get("verified")), None)
        match = match or next((item for item in emails if item.get("primary") and item.get("verified")), None)
        email, verified = (match or {}).get("email"), bool(match)
    if not subject or not email or verified is not True:
        raise HTTPException(403, "A verified provider email is required")
    identity = db.query(SocialIdentity).filter_by(provider=provider, subject=subject).first()
    if row.link_username:
        linked_user = db.query(User).filter(User.username == row.link_username).first()
        if not linked_user:
            raise HTTPException(409, "Saker account is unavailable")
        if identity and identity.username != row.link_username:
            raise HTTPException(409, "This provider identity is linked to another Saker account")
        if not identity:
            db.add(
                SocialIdentity(
                    id=uuid4().hex,
                    username=row.link_username,
                    provider=provider,
                    subject=subject,
                    email=email,
                    last_login_at=datetime.now(timezone.utc),
                )
            )
        else:
            identity.last_login_at = datetime.now(timezone.utc)
        db.commit()
        return None, row.return_to
    user = db.query(User).filter(User.username == identity.username).first() if identity else None
    if identity and not user:
        raise HTTPException(409, "Linked Saker account is unavailable")
    if not identity:
        existing = db.query(User).filter(User.email == email).first()
        if existing is not None:
            # Both sides have proven they own this address (the provider verified it and the
            # person verified it with Saker), so this is the same person: link instead of refusing.
            if not bool(existing.email_verified):
                raise HTTPException(
                    409, "This email belongs to a Saker account that isn't verified yet. Verify it, then try again."
                )
            user = existing
    created = False
    if not user:
        base = re.sub(r"[^a-z0-9_-]", "-", email.split("@", 1)[0].lower()).strip("-")[:40] or "falcon-user"
        username = base
        while db.query(User).filter_by(username=username).first():
            username = f"{base}-{secrets.token_hex(3)}"
        user = User(username=username, email=email, password=hash_password(secrets.token_urlsafe(48)), email_verified=1)
        db.add(user)
        db.flush()
        ensure_personal_organization(db, username)
        created = True
    if not identity:
        identity = SocialIdentity(
            id=uuid4().hex, username=user.username, provider=provider, subject=subject, email=email
        )
        db.add(identity)
    identity.last_login_at = datetime.now(timezone.utc)
    if not (user.display_name or "").strip() and (first := _first_name(profile)):
        user.display_name = first
    db.commit()
    # A brand-new account gets its own ticket kind, so the exchange can tell the browser it's a sign-up
    # (Saker's sign-up count for ads) without storing anything extra.
    purpose = SIGNUP_TICKET if created else SESSION_TICKET
    return token_record(db, str(user.username), purpose, 5 / 60), row.return_to


def _first_name(profile: dict) -> str:
    """The name Saker greets people by: Google's given name, else the first word of the full name (GitHub)."""
    name = str(profile.get("given_name") or "").strip() or str(profile.get("name") or "").strip().split(" ")[0]
    return name[:80]
