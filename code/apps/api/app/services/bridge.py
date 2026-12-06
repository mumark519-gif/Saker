"""Saker Connect: a folder on the person's own computer, used by agents like any other project.

The person runs a small script (``saker-connect.mjs``) in a folder. It holds a WebSocket open to the
API. Agent workers run in another process, so requests and replies travel through Redis lists:

    bridge:req:{project_id}   requests waiting for the computer
    bridge:res:{request_id}   the computer's reply to one request

When Redis can't be reached (local development, tests) an in-process transport is used instead.
"""

from __future__ import annotations

import hashlib
import json
import logging
import queue
import secrets
import threading
import time
import uuid
from typing import Any

from fastapi import HTTPException

from app.config import get_settings

logger = logging.getLogger(__name__)

PAIR_TTL = 600
ONLINE_TTL = 60
DEFAULT_TIMEOUT = 60
EXEC_TIMEOUT = 300

NOT_CONNECTED = "Your computer isn't connected. Run Saker Connect in the folder, then try again."


# ---------------------------------------------------------------- transport

class _Memory:
    def __init__(self) -> None:
        self._lists: dict[str, queue.Queue[str]] = {}
        self._kv: dict[str, tuple[str, float | None]] = {}
        self._lock = threading.Lock()

    def _q(self, key: str) -> queue.Queue[str]:
        with self._lock:
            return self._lists.setdefault(key, queue.Queue())

    def rpush(self, key: str, value: str, ex: int | None = None) -> None:
        self._q(key).put(value)

    def blpop(self, key: str, timeout: float) -> str | None:
        try:
            return self._q(key).get(timeout=max(0.01, timeout))
        except queue.Empty:
            return None

    def set(self, key: str, value: str, ex: int | None = None) -> None:
        with self._lock:
            self._kv[key] = (value, time.time() + ex if ex else None)

    def get(self, key: str) -> str | None:
        with self._lock:
            item = self._kv.get(key)
            if not item:
                return None
            value, exp = item
            if exp and exp < time.time():
                del self._kv[key]
                return None
            return value

    def delete(self, key: str) -> None:
        with self._lock:
            self._kv.pop(key, None)
            self._lists.pop(key, None)


class _Redis:
    def __init__(self, client: Any) -> None:
        self.c = client

    def rpush(self, key: str, value: str, ex: int | None = None) -> None:
        pipe = self.c.pipeline()
        pipe.rpush(key, value)
        if ex:
            pipe.expire(key, ex)
        pipe.execute()

    def blpop(self, key: str, timeout: float) -> str | None:
        out = self.c.blpop([key], timeout=max(1, int(round(timeout))))
        if not out:
            return None
        value = out[1]
        return value.decode() if isinstance(value, bytes) else value

    def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.c.set(key, value, ex=ex)

    def get(self, key: str) -> str | None:
        value = self.c.get(key)
        return value.decode() if isinstance(value, bytes) else value

    def delete(self, key: str) -> None:
        self.c.delete(key)


_transport: _Memory | _Redis | None = None
_transport_lock = threading.Lock()


def transport() -> _Memory | _Redis:
    global _transport
    if _transport is not None:
        return _transport
    with _transport_lock:
        if _transport is None:
            url = get_settings().redis_url
            chosen: _Memory | _Redis = _Memory()
            if url:
                try:
                    import redis

                    client = redis.from_url(url, socket_connect_timeout=1, socket_timeout=EXEC_TIMEOUT + 10)
                    client.ping()
                    chosen = _Redis(client)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Saker Connect: Redis unavailable (%s); using in-process transport", exc)
            _transport = chosen
    return _transport


def use_memory_transport() -> None:
    """Tests: force a fresh in-process transport."""
    global _transport
    _transport = _Memory()
    _local_cache.clear()


# ---------------------------------------------------------------- pairing and devices

def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_pairing_code(user_id: uuid.UUID) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(8))
    code = f"{raw[:4]}-{raw[4:]}"
    transport().set(f"bridge:pair:{code}", str(user_id), ex=PAIR_TTL)
    return code


def redeem_pairing_code(code: str) -> uuid.UUID | None:
    key = f"bridge:pair:{(code or '').strip().upper()}"
    t = transport()
    value = t.get(key)
    if not value:
        return None
    t.delete(key)
    return uuid.UUID(value)


def issue_device_token(user_id: uuid.UUID, project_id: uuid.UUID) -> str:
    token = "sk_conn_" + secrets.token_urlsafe(32)
    transport().set(f"bridge:device:{_hash(token)}", json.dumps({"user_id": str(user_id), "project_id": str(project_id)}))
    return token


def device_from_token(token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    raw = transport().get(f"bridge:device:{_hash(token or '')}")
    if not raw:
        return None
    data = json.loads(raw)
    return uuid.UUID(data["user_id"]), uuid.UUID(data["project_id"])


# ---------------------------------------------------------------- which projects live on a computer

_local_cache: dict[str, tuple[bool, float]] = {}


def mark_local(project_id: uuid.UUID) -> None:
    transport().set(f"bridge:local:{project_id}", "1")
    _local_cache[str(project_id)] = (True, time.time())


def is_local(project_id: uuid.UUID) -> bool:
    key = str(project_id)
    hit = _local_cache.get(key)
    if hit and (hit[0] or time.time() - hit[1] < 5):
        return hit[0]
    try:
        value = bool(transport().get(f"bridge:local:{key}"))
    except Exception:  # noqa: BLE001
        value = False
    _local_cache[key] = (value, time.time())
    return value


def set_online(project_id: uuid.UUID, info: dict[str, Any]) -> None:
    transport().set(f"bridge:online:{project_id}", json.dumps(info), ex=ONLINE_TTL)


def set_offline(project_id: uuid.UUID) -> None:
    transport().delete(f"bridge:online:{project_id}")


def online_info(project_id: uuid.UUID) -> dict[str, Any] | None:
    raw = transport().get(f"bridge:online:{project_id}")
    return json.loads(raw) if raw else None


# ---------------------------------------------------------------- calls from agents and the API

def call(project_id: uuid.UUID, op: str, args: dict[str, Any], *, timeout: float = DEFAULT_TIMEOUT) -> Any:
    """Ask the connected computer to do one operation and wait for its answer."""
    if not online_info(project_id):
        raise HTTPException(status_code=409, detail=NOT_CONNECTED)
    t = transport()
    req_id = uuid.uuid4().hex
    t.rpush(f"bridge:req:{project_id}", json.dumps({"id": req_id, "op": op, "args": args, "timeout": timeout}), ex=int(timeout) + 30)
    raw = t.blpop(f"bridge:res:{req_id}", timeout + 5)
    if raw is None:
        raise HTTPException(status_code=504, detail="Your computer didn't answer in time.")
    data = json.loads(raw)
    if not data.get("ok"):
        raise HTTPException(status_code=int(data.get("status") or 400), detail=str(data.get("error") or "That didn't work on your computer.")[:500])
    return data.get("result")


def next_request(project_id: uuid.UUID, wait: float = 1.0) -> dict[str, Any] | None:
    raw = transport().blpop(f"bridge:req:{project_id}", wait)
    return json.loads(raw) if raw else None


def deliver(req_id: str, payload: dict[str, Any]) -> None:
    if not req_id or len(req_id) > 64:
        return
    transport().rpush(f"bridge:res:{req_id}", json.dumps(payload), ex=120)
