from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import auth
from app.auth import get_current_user, hash_password, oauth2_scheme
from app.core.settings import settings
from app.database import get_db
from app.models import (
    AuditLogRecord,
    AuthSession,
    MFACredential,
    MFARecoveryCode,
    SocialIdentity,
    User,
    VerificationToken,
)
from app.services import oauth_service
from app.services.password_policy import PasswordPolicyError, validate_password
from app.services.privacy_service import (
    AccountDeletionBlocked,
    build_account_export,
    delete_account_data,
)
from app.services.rate_limit import client_identity
from app.services.security_service import (
    consume_recovery_code,
    consume_token,
    decrypt_secret,
    encrypt_secret,
    new_totp_secret,
    replace_recovery_codes,
    token_record,
    totp,
    valid_recovery_code,
    valid_token,
    verify_totp,
)

router = APIRouter(prefix="/account", tags=["account-security"])


class PasswordBody(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=256)


class TokenBody(BaseModel):
    token: str


class ResetBody(BaseModel):
    token: str
    new_password: str = Field(min_length=10, max_length=256)


class MfaCode(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class MfaLoginBody(BaseModel):
    challenge_token: str = Field(min_length=20, max_length=256)
    code: str = Field(min_length=6, max_length=64)


class DeleteAccountBody(BaseModel):
    current_password: str
    confirmation: str = Field(min_length=1, max_length=150)


class ResendVerificationBody(BaseModel):
    username: str = Field(min_length=1, max_length=150)


class OAuthExchangeBody(BaseModel):
    ticket: str = Field(min_length=20, max_length=256)


class UnlinkIdentityBody(BaseModel):
    current_password: str


@router.get("/me")
def account_me(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """The signed-in account, for Settings and the account menu. Never returns secrets."""
    user = db.query(User).filter(User.username == current_user).first()
    if user is None:
        raise HTTPException(404, "Account not found")
    mfa = db.query(MFACredential).filter(MFACredential.username == current_user, MFACredential.enabled == 1).first()
    from app.enterprise.billing.service import effective_plan

    return {
        "username": user.username,
        "display_name": user.display_name or None,
        "email": user.email,
        "email_verified": bool(user.email_verified),
        "mfa_enabled": mfa is not None,
        "plan": effective_plan(db, current_user),
    }


@router.get("/oauth/providers")
def oauth_providers():
    return {
        provider: bool(
            getattr(settings, f"{provider}_oauth_client_id", None)
            and getattr(settings, f"{provider}_oauth_client_secret", None)
        )
        for provider in oauth_service.PROVIDERS
    }


@router.get("/oauth/{provider}/start")
def oauth_start(provider: str, return_to: str = "/", db: Session = Depends(get_db)):
    authorization_url = oauth_service.begin(db, provider, return_to)
    return _oauth_start_response(provider, authorization_url)


@router.get("/oauth/{provider}/link-start")
def oauth_link_start(
    provider: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorization_url = oauth_service.begin(db, provider, "/", link_username=current_user)
    return _oauth_start_response(provider, authorization_url)


def _oauth_start_response(provider: str, authorization_url: str):
    from urllib.parse import parse_qs, urlparse

    state = parse_qs(urlparse(authorization_url).query)["state"][0]
    response = JSONResponse({"authorization_url": authorization_url})
    response.set_cookie(
        f"falcon_oauth_{provider}",
        state,
        max_age=600,
        httponly=True,
        secure=settings.env == "production",
        samesite="lax",
        path="/",
    )
    return response


@router.get("/oauth/{provider}/callback")
def oauth_callback(
    request: Request,
    provider: str,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
):
    try:
        if error or not code or not state:
            raise HTTPException(400, "Sign-in was cancelled.")
        browser_state = request.cookies.get(f"falcon_oauth_{provider}", "")
        if not browser_state or not hmac.compare_digest(
            hashlib.sha256(browser_state.encode()).digest(), hashlib.sha256(state.encode()).digest()
        ):
            raise HTTPException(400, "Sign-in expired. Please try again.")
        ticket, return_to = oauth_service.complete(db, provider, code, state)
    except HTTPException as exc:
        # Send the person back to the sign-in screen with a readable message, not a JSON page.
        message = exc.detail if isinstance(exc.detail, str) else "Sign-in failed. Please try again."
        if exc.status_code >= 500:
            message = f"{provider.title()} sign-in failed. Please try again."
        response = RedirectResponse(
            f"{settings.public_base_url.rstrip('/')}/#{urlencode({'oauth_error': message})}", status_code=303
        )
        response.delete_cookie(f"falcon_oauth_{provider}", path="/")
        return response
    response = RedirectResponse(
        f"{settings.public_base_url.rstrip('/')}{return_to}#{'oauth_ticket=' + ticket if ticket else 'oauth_linked=' + provider}",
        status_code=303,
    )
    response.delete_cookie(f"falcon_oauth_{provider}", path="/")
    return response


@router.post("/oauth/exchange")
def oauth_exchange(request: Request, body: OAuthExchangeBody, db: Session = Depends(get_db)):
    ticket = consume_token(db, body.ticket, oauth_service.SESSION_TICKET)
    new_account = False
    if not ticket:
        ticket = consume_token(db, body.ticket, oauth_service.SIGNUP_TICKET)
        new_account = ticket is not None
    if not ticket:
        raise HTTPException(400, "Invalid or expired OAuth ticket")
    user = db.query(User).filter(User.username == ticket.username).first()
    if not user:
        raise HTTPException(400, "Invalid or expired OAuth ticket")
    if bool(user.mfa_required):
        return {"mfa_required": True, "mfa_challenge": token_record(db, str(user.username), "mfa_login", 5 / 60)}
    from app.services.auth_service import issue_session

    session = issue_session(
        db,
        str(user.username),
        user_agent=request.headers.get("user-agent"),
        ip_address=client_identity(request, settings.trusted_proxy_hops),
    )
    # new_account tells the browser this sign-in created the account, so the site can count a sign-up.
    return {**session, "new_account": new_account}


@router.get("/oauth/identities")
def oauth_identities(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(SocialIdentity)
        .filter(SocialIdentity.username == current_user)
        .order_by(SocialIdentity.created_at)
        .all()
    )
    return [{"id": row.id, "provider": row.provider, "email": row.email, "created_at": row.created_at} for row in rows]


@router.post("/oauth/identities/{identity_id}/unlink")
def oauth_unlink(
    identity_id: str,
    body: UnlinkIdentityBody,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.username == current_user).first()
    if not user or not auth.verify_password(body.current_password, user.password):
        raise HTTPException(400, "Current password is incorrect")
    identity = (
        db.query(SocialIdentity)
        .filter(SocialIdentity.id == identity_id, SocialIdentity.username == current_user)
        .first()
    )
    if not identity:
        raise HTTPException(404, "Linked identity not found")
    provider = identity.provider
    db.delete(identity)
    db.add(AuditLogRecord(username=current_user, event="auth.social_identity_unlinked", details={"provider": provider}))
    db.commit()
    return {"message": "Provider identity unlinked"}


@router.get("/data-export")
def data_export(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payload = build_account_export(db, current_user)
    user = db.query(User).filter(User.username == current_user).first()
    if user and user.email and user.email_verified:
        from app.enterprise.billing import shared

        try:
            code_data = shared.code_account_export(user.email)
        except Exception:  # noqa: BLE001
            code_data = {"error": "Saker Code data couldn't be included right now. Download it from Saker Code settings."}
        if code_data is not None:
            payload["saker_code"] = code_data
    db.add(
        AuditLogRecord(
            username=current_user,
            event="account.data_exported",
            details={"format": payload["format"], "version": payload["version"]},
        )
    )
    db.commit()
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    return Response(
        content=body,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="falcon-account-export.json"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("")
def delete_account(
    body: DeleteAccountBody,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.username == current_user).first()
    if not user or not auth.verify_password(body.current_password, user.password):
        raise HTTPException(400, "Current password is incorrect")
    if body.confirmation != current_user:
        raise HTTPException(400, "Type your exact username to confirm account deletion")
    if user.email and user.email_verified:
        # One Saker account: delete the Saker Code side first (it also stops the subscription).
        # If that fails, nothing is deleted, so no data is left behind in either product.
        from app.enterprise.billing import shared

        try:
            shared.delete_code_account(user.email)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, "We couldn't delete your Saker Code data, so nothing was deleted. Try again in a minute.") from exc
    try:
        deletion_id = delete_account_data(db, current_user)
    except AccountDeletionBlocked as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    return {"message": "Account permanently deleted", "deletion_id": deletion_id}


@router.post("/verify-email")
def verify_email(body: TokenBody, db: Session = Depends(get_db)):
    row = consume_token(db, body.token, "email_verification")
    if not row:
        raise HTTPException(400, "Invalid or expired verification token")
    user = db.query(User).filter(User.username == row.username).first()
    if not user:
        raise HTTPException(404, "User not found")
    user.email_verified = 1
    db.query(VerificationToken).filter(
        VerificationToken.username == row.username,
        VerificationToken.purpose == "email_verification",
        VerificationToken.used == 0,
    ).update(
        {VerificationToken.used: 1},
        synchronize_session=False,
    )
    db.commit()
    return {"message": "Email verified"}


@router.post("/resend-verification")
def resend_verification(
    body: ResendVerificationBody,
    db: Session = Depends(get_db),
):
    name = body.username.strip()
    user = db.query(User).filter(User.username == name).first() or db.query(User).filter(User.email == name).first()
    raw = None
    if user and not bool(user.email_verified):
        db.query(VerificationToken).filter(
            VerificationToken.username == user.username,
            VerificationToken.purpose == "email_verification",
            VerificationToken.used == 0,
        ).update({VerificationToken.used: 1}, synchronize_session=False)
        db.commit()
        raw = token_record(db, user.username, "email_verification", 48)
        link = f"{settings.public_base_url}/verify-email?token={raw}"
        if user.email:
            from app.services import saker_email
            from app.services.security_service import send_designed

            send_designed(user.email, saker_email.verify_email(link, user.email))
    response = {"message": "If the account exists and is unverified, verification instructions have been issued."}
    if raw and settings.env != "production":
        response["verification_token"] = raw
    return response


class EmailCodeBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class EmailCodeVerifyBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=4, max_length=12)


@router.post("/email-code")
def request_email_code(body: EmailCodeBody, db: Session = Depends(get_db)):
    """Email a 6-digit sign-in code (like Claude's "Continue with email"). Works for new and existing accounts."""
    from app.services import email_code

    try:
        return email_code.request_code(db, body.email)
    except email_code.CodeError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/email-code/verify")
def verify_email_code(body: EmailCodeVerifyBody, request: Request, db: Session = Depends(get_db)):
    """Sign in with the code: returns a session (or the two-step check), creating the account on first use."""
    from app.services import email_code

    try:
        return email_code.verify_code(db, body.email, body.code, user_agent=request.headers.get("user-agent"),
                                      ip_address=client_identity(request, settings.trusted_proxy_hops))
    except email_code.CodeError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/request-password-reset")
def request_reset(username: str, db: Session = Depends(get_db)):
    # Accept a username or an email address; the answer is the same either way.
    ident = username.strip()
    user = db.query(User).filter(User.username == ident).first()
    if user is None and "@" in ident:
        user = db.query(User).filter(func.lower(User.email) == ident.lower()).first()
    if user:
        raw = token_record(db, str(user.username), "password_reset", 2)
        link = f"{settings.public_base_url.rstrip('/')}/?reset_token={raw}"
        sent = False
        if user.email:
            from app.services import saker_email
            from app.services.security_service import send_designed

            sent = send_designed(user.email, saker_email.reset_password(link))
    return {
        "message": "If the account exists, reset instructions have been issued.",
        "delivery": "email" if user and sent else "token_delivery_requires_smtp",
    }


@router.post("/reset-password")
def reset_password(body: ResetBody, db: Session = Depends(get_db)):
    row = valid_token(db, body.token, "password_reset")
    if not row:
        raise HTTPException(400, "Invalid or expired reset token")
    user = db.query(User).filter(User.username == row.username).first()
    if not user:
        raise HTTPException(404, "User not found")
    try:
        validate_password(body.new_password, username=str(user.username), email=str(user.email or ""))
    except PasswordPolicyError as exc:
        raise HTTPException(422, str(exc)) from exc
    row = consume_token(db, body.token, "password_reset")
    if not row:
        raise HTTPException(400, "Invalid or expired reset token")
    user.password = hash_password(body.new_password)
    db.query(AuthSession).filter(AuthSession.username == user.username, AuthSession.revoked == 0).update(
        {AuthSession.revoked: 1}, synchronize_session=False
    )
    db.commit()
    return {"message": "Password reset successfully"}


@router.post("/change-password")
def change_password(body: PasswordBody, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == current_user).first()
    if not user or not auth.verify_password(body.current_password, user.password):
        raise HTTPException(400, "Current password is incorrect")
    try:
        validate_password(body.new_password, username=str(user.username), email=str(user.email or ""))
    except PasswordPolicyError as exc:
        raise HTTPException(422, str(exc)) from exc
    user.password = hash_password(body.new_password)
    db.query(AuthSession).filter(AuthSession.username == current_user, AuthSession.revoked == 0).update(
        {AuthSession.revoked: 1}, synchronize_session=False
    )
    db.commit()
    return {"message": "Password changed"}


@router.post("/mfa/setup")
def mfa_setup(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    secret = new_totp_secret()
    # The secret is only displayed once; it is stored encrypted at rest by the deployment's DB encryption boundary.
    row = db.query(MFACredential).filter(MFACredential.username == current_user).first()
    if row and row.enabled:
        raise HTTPException(409, "Disable MFA before replacing its authenticator secret")
    if not row:
        row = MFACredential(username=current_user, secret_encrypted=encrypt_secret(secret), enabled=0)
        db.add(row)
    else:
        row.secret_encrypted = encrypt_secret(secret)
        row.enabled = 0
    db.commit()
    return {
        "secret": secret,
        "otpauth": "otpauth://totp/Saker:{0}?secret={1}&issuer=Saker".format(current_user, secret),
        "current_code": totp(secret),
    }


@router.post("/mfa/enable")
def mfa_enable(body: MfaCode, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(MFACredential).filter(MFACredential.username == current_user).first()
    if not row or not verify_totp(decrypt_secret(row.secret_encrypted), body.code):
        raise HTTPException(400, "Invalid MFA code")
    row.enabled = 1
    user = db.query(User).filter(User.username == current_user).first()
    user.mfa_required = 1
    db.commit()
    recovery_codes = replace_recovery_codes(db, current_user)
    return {"enabled": True, "recovery_codes": recovery_codes}


@router.post("/mfa/disable")
def mfa_disable(body: MfaCode, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(MFACredential).filter(MFACredential.username == current_user).first()
    if not row or not verify_totp(decrypt_secret(row.secret_encrypted), body.code):
        raise HTTPException(400, "Invalid MFA code")
    row.enabled = 0
    user = db.query(User).filter(User.username == current_user).first()
    user.mfa_required = 0
    db.query(MFARecoveryCode).filter(MFARecoveryCode.username == current_user).delete(synchronize_session=False)
    db.commit()
    return {"enabled": False}


@router.get("/mfa/status")
def mfa_status(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    credential = (
        db.query(MFACredential)
        .filter(
            MFACredential.username == current_user,
            MFACredential.enabled == 1,
        )
        .first()
    )
    remaining = (
        db.query(MFARecoveryCode)
        .filter(
            MFARecoveryCode.username == current_user,
            MFARecoveryCode.used == 0,
        )
        .count()
    )
    return {"enabled": credential is not None, "recovery_codes_remaining": remaining}


@router.post("/mfa/recovery-codes")
def rotate_recovery_codes(
    body: MfaCode,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    credential = (
        db.query(MFACredential)
        .filter(
            MFACredential.username == current_user,
            MFACredential.enabled == 1,
        )
        .first()
    )
    if not credential or not verify_totp(decrypt_secret(credential.secret_encrypted), body.code):
        raise HTTPException(400, "Invalid MFA code")
    codes = replace_recovery_codes(db, current_user)
    db.add(
        AuditLogRecord(
            username=current_user,
            event="account.mfa_recovery_codes_rotated",
            details={"count": len(codes)},
        )
    )
    db.commit()
    return {"recovery_codes": codes}


@router.post("/mfa/login")
def mfa_login(request: Request, body: MfaLoginBody, db: Session = Depends(get_db)):
    from app.services.auth_service import issue_session
    from app.services.security_service import valid_token

    challenge = valid_token(db, body.challenge_token, "mfa_login")
    if not challenge:
        raise HTTPException(400, "Invalid or expired MFA challenge")
    credential = (
        db.query(MFACredential)
        .filter(
            MFACredential.username == challenge.username,
            MFACredential.enabled == 1,
        )
        .first()
    )
    if not credential:
        raise HTTPException(400, "Invalid MFA code")
    totp_valid = verify_totp(decrypt_secret(credential.secret_encrypted), body.code)
    recovery_valid = valid_recovery_code(db, str(challenge.username), body.code)
    if not totp_valid and not recovery_valid:
        raise HTTPException(400, "Invalid MFA code")
    # Consume only after the code passes, allowing a user to correct one typo.
    consumed = consume_token(db, body.challenge_token, "mfa_login")
    if not consumed:
        raise HTTPException(400, "Invalid or expired MFA challenge")
    if recovery_valid and not consume_recovery_code(db, str(challenge.username), body.code):
        raise HTTPException(400, "Invalid MFA code")
    return issue_session(
        db,
        str(challenge.username),
        user_agent=request.headers.get("user-agent"),
        ip_address=client_identity(request, settings.trusted_proxy_hops),
    )


@router.get("/sessions")
def sessions(
    token: str = Depends(oauth2_scheme),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        current_id = str(auth.jwt.decode(token, settings.secret_key, algorithms=[auth.ALGORITHM]).get("jti") or "")
    except Exception:
        current_id = ""
    now = datetime.now(timezone.utc)
    rows = (
        db.query(AuthSession).filter(AuthSession.username == current_user).order_by(AuthSession.created_at.desc()).all()
    )
    new_environment_ids = {
        str(event.details.get("session_id"))
        for event in db.query(AuditLogRecord).filter(
            AuditLogRecord.username == current_user,
            AuditLogRecord.event == "auth.new_environment_detected",
        )
        if isinstance(event.details, dict) and event.details.get("session_id")
    }
    return [
        {
            "id": r.id,
            "user_agent": r.user_agent,
            "ip_address": r.ip_address,
            "created_at": r.created_at,
            "expires_at": r.expires_at,
            "revoked": bool(r.revoked),
            "active": not bool(r.revoked)
            and (r.expires_at.replace(tzinfo=timezone.utc) if r.expires_at.tzinfo is None else r.expires_at) > now,
            "current": r.id == current_id,
            "last_seen_at": r.last_seen_at,
            "new_environment": r.id in new_environment_ids,
        }
        for r in rows
    ]


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(AuthSession).filter(AuthSession.id == session_id, AuthSession.username == current_user).first()
    if not row:
        raise HTTPException(404, "Session not found")
    row.revoked = 1
    db.add(AuditLogRecord(username=current_user, event="auth.session_revoked", details={"session_id": row.id}))
    db.commit()
    return {"message": "Session revoked"}


@router.post("/sessions/revoke-others")
def revoke_other_sessions(
    token: str = Depends(oauth2_scheme),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payload = auth.jwt.decode(token, settings.secret_key, algorithms=[auth.ALGORITHM])
    current_id = str(payload.get("jti") or "")
    count = (
        db.query(AuthSession)
        .filter(AuthSession.username == current_user, AuthSession.id != current_id, AuthSession.revoked == 0)
        .update({AuthSession.revoked: 1}, synchronize_session=False)
    )
    db.add(AuditLogRecord(username=current_user, event="auth.other_sessions_revoked", details={"count": count}))
    db.commit()
    return {"message": "Other sessions revoked", "revoked_count": count}


class HandoffToCodeBody(BaseModel):
    next: str = Field(default="/app", max_length=500)


class HandoffExchangeBody(BaseModel):
    token: str = Field(min_length=10, max_length=4000)


def _safe_next(path: str) -> str:
    # Only same-site paths, never another host.
    return path if path.startswith("/") and not path.startswith("//") and "\\" not in path else "/app"


@router.post("/handoff/code")
def handoff_to_code(body: HandoffToCodeBody, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """A one-time link that opens Saker Code already signed in as this person."""
    from urllib.parse import quote

    from app.services import handoff

    if not (settings.saker_code_public_url and settings.saker_internal_token):
        raise HTTPException(503, "Shared sign-in isn't configured.")
    user = db.query(User).filter(User.username == current_user).first()
    if user is None or not user.email or not bool(user.email_verified):
        raise HTTPException(403, "Verify your email to use Saker Code.")
    token = handoff.issue(settings.saker_internal_token, audience="saker-code", email=str(user.email),
                           name=str(user.display_name or user.username))
    base = settings.saker_code_public_url.rstrip("/")
    return {"url": f"{base}/auth/continue#token={token}&next={quote(_safe_next(body.next), safe='/')}"}


@router.post("/handoff/desktop")
def handoff_to_desktop(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Signed in here in the browser: a one-time token that signs Saker for desktop in as this person.

    Like Claude's desktop app, the app opens the browser to sign in, and the browser hands back to the app
    with a saker:// link. The token lasts two minutes, works once, and needs a confirmed email.
    """
    from app.services import handoff

    if not settings.saker_internal_token:
        raise HTTPException(503, "Signing in through the browser isn't set up yet. Sign in in the app instead.")
    user = db.query(User).filter(User.username == current_user).first()
    if user is None or not user.email or not bool(user.email_verified):
        raise HTTPException(403, "Confirm your email first, then try again.")
    token = handoff.issue(settings.saker_internal_token, audience="saker-work", email=str(user.email),
                           name=str(user.display_name or user.username))
    return {"token": token}


@router.post("/handoff/exchange")
def handoff_exchange(request: Request, body: HandoffExchangeBody, db: Session = Depends(get_db)):
    """Finish a sign-in that started in Saker Code."""
    import secrets
    from datetime import timedelta

    from app.services import handoff

    try:
        claims = handoff.verify(settings.saker_internal_token or "", body.token, audience="saker-work")
    except handoff.HandoffError as exc:
        raise HTTPException(400, str(exc)) from exc
    user = (
        db.query(User)
        .filter(func.lower(User.email) == str(claims["email"]), User.email_verified == 1)
        .first()
    )
    if user is None:
        raise HTTPException(404, "No Saker account uses this email yet. Create one to continue.")
    digest = handoff.nonce_hash(claims)
    if db.query(VerificationToken).filter(VerificationToken.token_hash == digest).first():
        raise HTTPException(400, "This sign-in link was already used. Sign in again.")
    now_ts = datetime.now(timezone.utc)
    db.add(VerificationToken(
        id=secrets.token_hex(16), username=str(user.username), token_hash=digest, purpose="handoff",
        expires_at=now_ts + timedelta(seconds=handoff.TTL_SECONDS), used=1, created_at=now_ts,
    ))
    db.commit()
    if bool(user.mfa_required):
        return {"mfa_required": True, "mfa_challenge": token_record(db, str(user.username), "mfa_login", 5 / 60)}
    from app.services.auth_service import issue_session

    return issue_session(
        db,
        str(user.username),
        user_agent=request.headers.get("user-agent"),
        ip_address=client_identity(request, settings.trusted_proxy_hops),
    )


@router.post("/logout")
def logout(
    token: str = __import__("fastapi", fromlist=["Depends"]).Depends(oauth2_scheme), db: Session = Depends(get_db)
):
    try:
        payload = auth.jwt.decode(token, settings.secret_key, algorithms=[auth.ALGORITHM])
        jti = payload.get("jti")
        if jti:
            row = db.query(AuthSession).filter(AuthSession.id == str(jti)).first()
            if row:
                row.revoked = 1
                db.commit()
    except Exception:
        pass
    return {"message": "Logged out"}
