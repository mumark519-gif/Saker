"""Use the person's tool servers (MCP) from Saker Work.

People connect tool servers such as Notion, Linear or Jira once, in Saker Code (Skills and tools
→ Tools). Keys and sign-in tokens stay there. Saker Work asks Saker Code, over the internal
network with SAKER_INTERNAL_TOKEN, which servers a person has and asks it to run a tool.

Read-only tools may run as evidence steps. Anything else runs only as an approved action: Saker
Code refuses a write unless ``allow_write`` is sent, and Work sends it only after the person
approved the exact tool and arguments.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import User

logger = logging.getLogger(__name__)
CACHE_SECONDS = 60
_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}


class McpBridgeError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(settings.saker_billing_api_url and settings.saker_internal_token)


def _email(db: Session, username: str) -> str | None:
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.email or not user.email_verified:
        return None
    return user.email.strip().lower()


def _url(path: str) -> str:
    return f"{settings.saker_billing_api_url.rstrip('/')}{path}"


def servers(db: Session, username: str, *, fresh: bool = False) -> list[dict[str, Any]]:
    """The person's connected tool servers and their tools. Empty when unavailable; never raises."""
    if not enabled():
        return []
    email = _email(db, username)
    if not email:
        return []
    hit = _cache.get(email)
    if hit and hit[0] > time.monotonic() and not fresh:
        return hit[1]
    try:
        response = httpx.get(_url("/api/internal/mcp/servers"), params={"email": email},
                             headers={"X-Saker-Internal-Token": settings.saker_internal_token}, timeout=3.0)
        response.raise_for_status()
        found = [s for s in response.json().get("servers", []) if isinstance(s, dict) and s.get("name")]
    except Exception as exc:  # noqa: BLE001 - tool servers are optional; never break task creation
        logger.warning("Tool server lookup failed: %s", exc)
        return []
    _cache[email] = (time.monotonic() + CACHE_SECONDS, found)
    return found


def server(db: Session, username: str, name: str) -> dict[str, Any]:
    found = next((s for s in servers(db, username, fresh=True) if s.get("name") == name), None)
    if found is None:
        raise McpBridgeError(f"The {name} tool server isn't connected. Connect it in Saker Code under Skills and tools.")
    return found


def mentioned(goal: str, names: list[str]) -> list[str]:
    """Server names the request mentions ("check Linear for…" → linear)."""
    text = goal.lower()
    out = []
    for name in names:
        parts = [re.escape(p) for p in re.split(r"[-_ ]+", name.lower()) if p]
        spoken = "[ _-]?".join(parts)
        if re.search(rf"\b{spoken}\b", text):
            out.append(name)
    return out


def call(db: Session, username: str, server_name: str, tool: str, arguments: dict[str, Any], *,
         allow_write: bool) -> dict[str, Any]:
    email = _email(db, username)
    if not enabled() or not email:
        raise McpBridgeError("Tool servers aren't available for this account.")
    try:
        response = httpx.post(
            _url("/api/internal/mcp/call"),
            json={"email": email, "server": server_name, "tool": tool, "arguments": arguments,
                  "allow_write": allow_write},
            headers={"X-Saker-Internal-Token": settings.saker_internal_token},
            timeout=90.0,
        )
        response.raise_for_status()
        out = response.json()
    except httpx.HTTPError as exc:
        raise McpBridgeError("Couldn't reach Saker Code to run the tool.") from exc
    if not out.get("ok"):
        raise McpBridgeError(str(out.get("error") or "The tool call failed."))
    return {"server": server_name, "tool": tool, "arguments": arguments, "result": out.get("result"),
            "is_error": False, "allow_write": allow_write}


def tool_menu(server_info: dict[str, Any], *, read_only: bool) -> list[dict[str, Any]]:
    tools = [t for t in server_info.get("tools") or [] if isinstance(t, dict) and t.get("name")]
    if read_only:
        tools = [t for t in tools if t.get("read_only")]
    return [{"name": t["name"], "description": str(t.get("description") or "")[:300],
             "inputSchema": t.get("inputSchema") or {"type": "object"}} for t in tools][:40]


def parse_choice(text: str, menu: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """Model reply → (tool, arguments). The tool must be on the menu."""
    import json

    raw = str(text or "")
    try:
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError) as exc:
        raise McpBridgeError("Saker couldn't decide which tool to use. Add details with Steer and resume.") from exc
    name = data.get("tool")
    arguments = data.get("arguments") if isinstance(data.get("arguments"), dict) else {}
    if not name:
        raise McpBridgeError("None of this server's tools fit the request.")
    if name not in {t["name"] for t in menu}:
        raise McpBridgeError(f"{name} isn't one of the tools Saker may use for this step.")
    return str(name), arguments
