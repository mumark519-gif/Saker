from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet, InvalidToken
from passlib.context import CryptContext

from app.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

_FERNET_PREFIX = "fernet:"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _fernet() -> Fernet:
    """Derive a stable Fernet key from APP_SECRET_KEY (url-safe base64 32 bytes)."""
    settings = get_settings()
    digest = hashlib.sha256(settings.app_secret_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _legacy_xor_encrypt(plaintext: str) -> str:
    settings = get_settings()
    key = hashlib.sha256(settings.app_secret_key.encode("utf-8")).digest()
    raw = plaintext.encode("utf-8")
    out = bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))
    return out.hex()


def _legacy_xor_decrypt(ciphertext_hex: str) -> str:
    settings = get_settings()
    key = hashlib.sha256(settings.app_secret_key.encode("utf-8")).digest()
    raw = bytes.fromhex(ciphertext_hex)
    out = bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))
    return out.decode("utf-8")


def encrypt_secret(plaintext: str) -> str:
    """Fernet vault for server-side secrets. Prefix distinguishes from legacy XOR blobs."""
    token = _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{_FERNET_PREFIX}{token}"


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt Fernet secrets; fall back to legacy XOR hex for migration."""
    if ciphertext.startswith(_FERNET_PREFIX):
        token = ciphertext[len(_FERNET_PREFIX) :]
        try:
            return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("invalid encrypted secret") from exc
    # Legacy HMAC/XOR hex vault
    try:
        return _legacy_xor_decrypt(ciphertext)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("invalid encrypted secret") from exc


def session_expiry() -> datetime:
    settings = get_settings()
    return datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)


def constant_time_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)
