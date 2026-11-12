from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from passlib.context import CryptContext

from app.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def encrypt_secret(plaintext: str) -> str:
    """Simple HMAC-blinded XOR vault for server-side secrets (dev-grade)."""
    settings = get_settings()
    key = hashlib.sha256(settings.app_secret_key.encode("utf-8")).digest()
    raw = plaintext.encode("utf-8")
    out = bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))
    return out.hex()


def decrypt_secret(ciphertext_hex: str) -> str:
    settings = get_settings()
    key = hashlib.sha256(settings.app_secret_key.encode("utf-8")).digest()
    raw = bytes.fromhex(ciphertext_hex)
    out = bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))
    return out.decode("utf-8")


def session_expiry() -> datetime:
    settings = get_settings()
    return datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)


def constant_time_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)
