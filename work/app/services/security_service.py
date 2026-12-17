from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import smtplib
import struct
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from cryptography.fernet import Fernet
from sqlalchemy import update

from app.core.settings import settings
from app.models import MFARecoveryCode, VerificationToken


def now():
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """Normalize database datetimes before comparing them.

    SQLite drops timezone metadata from ``DateTime`` values even when the
    application writes an aware UTC datetime. A naive value read back from the
    database therefore represents UTC, rather than local server time.
    """
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def token_record(db, username, purpose, hours=24):
    raw = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    row = VerificationToken(
        id=secrets.token_hex(16),
        username=username,
        token_hash=digest,
        purpose=purpose,
        expires_at=now() + timedelta(hours=hours),
        used=0,
        created_at=now(),
    )
    db.add(row)
    db.commit()
    return raw


def consume_token(db, raw, purpose):
    row = valid_token(db, raw, purpose)
    if not row:
        return None
    # Claim the token with a compare-and-set so concurrent requests cannot
    # both pass a one-time verification or MFA challenge.
    if hasattr(db, "execute"):
        claimed = db.execute(
            update(VerificationToken)
            .where(
                VerificationToken.id == row.id,
                VerificationToken.used == 0,
            )
            .values(used=1)
        )
        if claimed.rowcount != 1:
            db.rollback()
            return None
    else:  # Small protocol-compatible doubles used by unit tests.
        row.used = 1
    row.used = 1
    db.commit()
    return row


def valid_token(db, raw, purpose):
    """Return an unexpired one-time token without consuming it."""
    digest = hashlib.sha256(raw.encode()).hexdigest()
    row = (
        db.query(VerificationToken)
        .filter(
            VerificationToken.token_hash == digest,
            VerificationToken.purpose == purpose,
            VerificationToken.used == 0,
        )
        .first()
    )
    if not row or as_utc(row.expires_at) < now():
        return None
    return row


def send_email(to, subject, body, html=None):
    if not settings.smtp_from or not (settings.resend_api_key or settings.smtp_host):
        return False
    if settings.resend_api_key:
        _send_with_resend(settings.resend_api_key, settings.smtp_from, to, subject, body, html)
        return True
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password or "")
        smtp.send_message(msg)
    return True


def send_designed(to, email):
    """Send one of Saker's designed emails (saker_email.Email): the logo, a button and a plain-text copy."""
    from app.services import saker_email

    page, text = saker_email.render(email, site=settings.public_base_url)
    return send_email(to, email.subject, text, html=page)


def _send_with_resend(api_key, sender, to, subject, body, html=None):
    message = {"from": sender, "to": [to], "subject": subject, "text": body}
    if html:
        message["html"] = html
    payload = json.dumps(message).encode("utf-8")
    request = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "saker"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        if response.status >= 300:
            raise RuntimeError(f"Email provider returned {response.status}")


def _fernet():
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode()).digest())
    return Fernet(key)


def encrypt_secret(value):
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(value):
    return _fernet().decrypt(value.encode()).decode()


def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp(secret, for_time=None):
    for_time = int(for_time or time.time())
    counter = for_time // 30
    key = base64.b32decode(
        secret + "=" * ((8 - len(secret) % 8) % 8),
        casefold=True,
    )
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 15
    code = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 1000000
    return f"{code:06d}"


def verify_totp(secret, code):
    return any(hmac.compare_digest(totp(secret, time.time() + i * 30), str(code).zfill(6)) for i in (-1, 0, 1))


def _recovery_digest(code: str) -> str:
    normalized = str(code).strip().replace("-", "").upper()
    return hashlib.sha256(normalized.encode()).hexdigest()


def replace_recovery_codes(db, username: str, count: int = 10) -> list[str]:
    """Rotate recovery codes and return their plaintext exactly once."""
    db.query(MFARecoveryCode).filter(MFARecoveryCode.username == username).delete(synchronize_session=False)
    codes: list[str] = []
    for _ in range(count):
        raw = secrets.token_hex(6).upper()
        displayed = "-".join(raw[index : index + 4] for index in range(0, 12, 4))
        codes.append(displayed)
        db.add(
            MFARecoveryCode(
                id=secrets.token_hex(16),
                username=username,
                code_hash=_recovery_digest(displayed),
                used=0,
                created_at=now(),
            )
        )
    db.commit()
    return codes


def consume_recovery_code(db, username: str, code: str) -> bool:
    digest = _recovery_digest(code)
    claimed = db.execute(
        update(MFARecoveryCode)
        .where(
            MFARecoveryCode.username == username,
            MFARecoveryCode.code_hash == digest,
            MFARecoveryCode.used == 0,
        )
        .values(used=1, used_at=now())
    )
    if claimed.rowcount != 1:
        db.rollback()
        return False
    db.commit()
    return True


def valid_recovery_code(db, username: str, code: str) -> bool:
    digest = _recovery_digest(code)
    return (
        db.query(MFARecoveryCode)
        .filter(
            MFARecoveryCode.username == username,
            MFARecoveryCode.code_hash == digest,
            MFARecoveryCode.used == 0,
        )
        .first()
        is not None
    )
