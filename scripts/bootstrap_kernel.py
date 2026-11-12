#!/usr/bin/env python3
"""Write remaining Kernel AI scaffold files. Idempotent."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def w(rel: str, content: str) -> None:
    path = ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.lstrip("\n") if content.startswith("\n") else content, encoding="utf-8", newline="\n")
    print("wrote", rel)


def main() -> None:
    # ---------- security / logging / deps ----------
    w(
        "apps/api/app/security.py",
        '''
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
''',
    )

    w(
        "apps/api/app/logging_setup.py",
        '''
from __future__ import annotations

import logging
import sys
import uuid
from contextvars import ContextVar

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        return True


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            '{"level":"%(levelname)s","request_id":"%(request_id)s","logger":"%(name)s","msg":%(message)s}'
        )
    )
    handler.addFilter(RequestIdFilter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())


def new_request_id() -> str:
    return uuid.uuid4().hex[:16]
''',
    )

    w(
        "apps/api/app/deps.py",
        '''
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import SessionToken, User
from app.security import constant_time_eq, hash_token

SESSION_COOKIE = "kernel_session"


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    kernel_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    x_csrf_token: str | None = Header(default=None),
) -> User:
    if not kernel_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    row = (
        db.query(SessionToken)
        .filter(SessionToken.token_hash == hash_token(kernel_session), SessionToken.revoked.is_(False))
        .first()
    )
    if not row or row.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")
    if request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
        if not x_csrf_token or not constant_time_eq(x_csrf_token, row.csrf_token):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User missing")
    request.state.session_row = row
    return user


def get_optional_user(
    db: Session = Depends(get_db),
    kernel_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> User | None:
    if not kernel_session:
        return None
    row = (
        db.query(SessionToken)
        .filter(SessionToken.token_hash == hash_token(kernel_session), SessionToken.revoked.is_(False))
        .first()
    )
    if not row:
        return None
    return db.get(User, row.user_id)


def owned_project(db: Session, user: User, project_id: uuid.UUID):
    from app.models import Project

    project = db.get(Project, project_id)
    if not project or project.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project
''',
    )

    print("bootstrap_core_done")


if __name__ == "__main__":
    main()
