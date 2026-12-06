"""Saker's memory, shared with Saker Code.

Saker (Work) keeps the memories; Code reads them for its prompts and adds or removes them through
Saker's private API, signed with SAKER_INTERNAL_TOKEN. If Saker can't be reached, Code just works
without memory.
"""
from __future__ import annotations

import logging
import time

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)
_cache: dict[str, tuple[float, dict]] = {}
CACHE_SECONDS = 30

REMEMBER_SPEC = {
    "name": "remember",
    "description": ("Save one short, lasting fact about the person for future chats (shared with Saker): their role, "
                    "projects, stack, and how they like you to work. Use it when they ask you to remember something or "
                    "clearly state something durable. Not for one-off task details or secrets."),
    "parameters": {"type": "object", "properties": {"fact": {"type": "string"}}, "required": ["fact"]},
}
FORGET_SPEC = {
    "name": "forget",
    "description": "Remove what you remember about something when the person asks you to forget it.",
    "parameters": {"type": "object", "properties": {"about": {"type": "string"}}, "required": ["about"]},
}


def configured() -> bool:
    s = get_settings()
    return bool(s.saker_work_url and s.saker_internal_token)


def _url(path: str) -> str:
    return f"{get_settings().saker_work_url.rstrip('/')}/api/internal/memory{path}"


def _headers() -> dict[str, str]:
    return {"X-Saker-Internal-Token": get_settings().saker_internal_token}


def lookup(email: str | None) -> dict:
    """{"enabled": bool, "prompt": str} for this person; empty when unavailable."""
    if not email or not configured():
        return {"enabled": False, "prompt": ""}
    hit = _cache.get(email)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        r = httpx.get(_url(""), params={"email": email}, headers=_headers(), timeout=4)
        data = r.json() if r.status_code == 200 else {"enabled": False, "prompt": ""}
    except Exception as exc:  # noqa: BLE001 - memory is best-effort
        logger.info("shared memory unavailable: %s", type(exc).__name__)
        data = hit[1] if hit else {"enabled": False, "prompt": ""}
    _cache[email] = (time.monotonic(), data)
    return data


def prompt(email: str | None) -> str:
    return str(lookup(email).get("prompt") or "")


def tool_specs(email: str | None) -> list[dict]:
    return [REMEMBER_SPEC, FORGET_SPEC] if lookup(email).get("enabled") else []


def run(email: str | None, name: str, args: dict) -> dict:
    if not email or not configured():
        return {"ok": False, "reason": "Memory isn't available."}
    _cache.pop(email, None)
    try:
        if name == "remember":
            r = httpx.post(_url("/remember"), json={"email": email, "fact": str(args.get("fact") or "")[:500]},
                           headers=_headers(), timeout=6)
        else:
            r = httpx.post(_url("/forget"), json={"email": email, "about": str(args.get("about") or "")[:200]},
                           headers=_headers(), timeout=6)
        data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": f"Couldn't reach memory ({type(exc).__name__})."}
    return {"ok": bool(data.get("ok")), **data}
