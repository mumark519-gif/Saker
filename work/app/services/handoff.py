"""One Saker sign-in across Saker Work and Saker Code.

Each product keeps its own session, but a person signs in once. When they move
from one app to the other, the app they're in issues a short-lived handoff
token for the other one. The token is signed with a key derived from the shared
SAKER_INTERNAL_TOKEN, names the app it is for, lasts two minutes and works once.

The same format lives in code/apps/api/app/services/handoff.py; keep the two in step.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

TTL_SECONDS = 120
_CONTEXT = b"saker-handoff-v1"


class HandoffError(ValueError):
    pass


def _key(secret: str) -> bytes:
    return hmac.new(secret.encode(), _CONTEXT, hashlib.sha256).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue(secret: str, *, audience: str, email: str, name: str = "", now: float | None = None) -> str:
    if not secret:
        raise HandoffError("Shared sign-in isn't configured.")
    issued = int(now if now is not None else time.time())
    payload = {
        "v": 1,
        "aud": audience,
        "email": email.lower().strip(),
        "name": name,
        "iat": issued,
        "exp": issued + TTL_SECONDS,
        "nonce": secrets.token_urlsafe(18),
    }
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_key(secret), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify(secret: str, token: str, *, audience: str, now: float | None = None) -> dict[str, Any]:
    if not secret:
        raise HandoffError("Shared sign-in isn't configured.")
    try:
        body, sig = token.split(".", 1)
        expected = _b64(hmac.new(_key(secret), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            raise HandoffError("This sign-in link isn't valid.")
        payload = json.loads(_unb64(body))
    except HandoffError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HandoffError("This sign-in link isn't valid.") from exc
    current = int(now if now is not None else time.time())
    if payload.get("v") != 1 or payload.get("aud") != audience:
        raise HandoffError("This sign-in link isn't valid.")
    if int(payload.get("exp", 0)) < current:
        raise HandoffError("This sign-in link has expired. Sign in again.")
    if not payload.get("email") or "@" not in str(payload["email"]) or not payload.get("nonce"):
        raise HandoffError("This sign-in link isn't valid.")
    return payload


def nonce_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(f"handoff:{payload['nonce']}".encode()).hexdigest()
