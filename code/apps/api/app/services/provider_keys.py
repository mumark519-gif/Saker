"""Bring your own model provider key.

Users can add their own Anthropic, OpenAI or Google key. Requests that
run on a user's own key use it instead of Saker's and are not charged credits.
Keys are encrypted at rest and never returned to the browser.
"""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.ai.registry import bind_user_keys
from app.models import UserProviderKey
from app.security import decrypt_secret, encrypt_secret

PROVIDERS = {
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "google": "Google Gemini",
    "xai": "xAI (Grok)",
}


def _validate(provider: str, key: str) -> str:
    if provider not in PROVIDERS:
        raise ValueError("Choose Anthropic, OpenAI, Google Gemini or xAI.")
    key = key.strip()
    if len(key) < 20 or len(key) > 400 or any(c.isspace() for c in key):
        raise ValueError(f"That doesn't look like a {PROVIDERS[provider]} API key. Paste the whole key without spaces.")
    return key


def list_keys(db: Session, user_id: uuid.UUID) -> list[dict]:
    rows = db.query(UserProviderKey).filter(UserProviderKey.user_id == user_id).all()
    saved = {row.provider: row for row in rows}
    return [
        {"provider": p, "name": name, "connected": p in saved, "last4": saved[p].last4 if p in saved else None,
         "added_at": saved[p].created_at.isoformat() if p in saved and saved[p].created_at else None}
        for p, name in PROVIDERS.items()
    ]


def save_key(db: Session, user_id: uuid.UUID, provider: str, key: str) -> None:
    key = _validate(provider, key)
    row = db.query(UserProviderKey).filter_by(user_id=user_id, provider=provider).first()
    if row is None:
        row = UserProviderKey(user_id=user_id, provider=provider, key_encrypted="", last4="")
        db.add(row)
    row.key_encrypted = encrypt_secret(key)
    row.last4 = key[-4:]
    db.commit()


def delete_key(db: Session, user_id: uuid.UUID, provider: str) -> None:
    db.query(UserProviderKey).filter_by(user_id=user_id, provider=provider).delete()
    db.commit()


def user_keys(db: Session, user_id: uuid.UUID) -> dict[str, str]:
    keys: dict[str, str] = {}
    for row in db.query(UserProviderKey).filter(UserProviderKey.user_id == user_id).all():
        try:
            keys[row.provider] = decrypt_secret(row.key_encrypted)
        except Exception:  # a key that no longer decrypts is skipped, never surfaced
            continue
    return keys


def bind_for_user(db: Session, user_id: uuid.UUID | None) -> None:
    """Use this user's own keys, if any, for the rest of the request or agent run."""
    bind_user_keys(user_keys(db, user_id) if user_id else {})


def has_own_key(db: Session, user_id: uuid.UUID, provider: str) -> bool:
    return db.query(UserProviderKey.id).filter_by(user_id=user_id, provider=provider).first() is not None
