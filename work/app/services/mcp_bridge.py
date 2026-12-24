"""Use the person's tool servers (MCP) from Saker Work.

People connect tool servers such as Notion, Linear or Jira once, in Saker Code (Skills and tools
→ Tools). Keys and sign-in tokens stay there. Saker Work asks Saker Code, over the internal
network with SAKER_INTERNAL_TOKEN, which servers a person has and asks it to run a tool.

Read-only tools may run as evidence steps. Anything else runs only as an approved action: Saker
Code refuses a write unless ``allow_write`` is sent, and Work sends it only after the person
approved the exact tool and arguments.

Reliability, so connected apps keep working through small hiccups:
- The server list is cached for a minute; if Saker Code can't be reached, the last list that
  worked (up to six hours old) is used instead of acting as if nothing were connected.
- A call that never reached Saker Code is retried once. A busy reply (502/503/504) is retried
  once only for read-only tools; a change is never sent twice.
- What the app said goes back to the agent: its own error text (so it can fix the arguments and
  try again) and its result as plain text rather than raw protocol JSON.
- An expired sign-in raises ``McpSignInNeeded`` so the chat can show a Reconnect card.
"""
from __future__ import annotations

import json
import logging
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import User

logger = logging.getLogger(__name__)
CACHE_SECONDS = 60
STALE_SECONDS = 6 * 3600
RETRY_PAUSE_SECONDS = 0.8
BUSY = {502, 503, 504}
MAX_RESULT_TEXT = 20_000
_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_last_good: dict[str, tuple[float, list[dict[str, Any]]]] = {}


class McpBridgeError(RuntimeError):
    pass


class McpSignInNeeded(McpBridgeError):
    """The app's sign-in expired or was revoked: the person has to reconnect it."""

    def __init__(self, server: str):
        self.server = server
        super().__init__(f"{display_name(server)} needs you to sign in again.")


@lru_cache(maxsize=1)
def _catalog_names() -> dict[str, str]:
    try:
        rows = json.loads(Path(__file__).with_name("connector_catalog.json").read_text())
    except (OSError, ValueError):
        return {}
    return {str(r["id"]).lower(): str(r["name"]) for r in rows if isinstance(r, dict) and r.get("id") and r.get("name")}


def display_name(server: str) -> str:
    """How an app is named on screen: "notion" -> "Notion", "my-crm" -> "My crm"."""
    raw = str(server or "").strip()
    known = _catalog_names().get(raw.lower())
    if known:
        return known
    words = re.sub(r"[-_]+", " ", raw).strip()
    if not words:
        return "This app"
    return words if any(c.isupper() for c in words) else words[0].upper() + words[1:]


def enabled() -> bool:
    return bool(settings.saker_billing_api_url and settings.saker_internal_token)


def _email(db: Session, username: str) -> str | None:
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.email or not user.email_verified:
        return None
    return user.email.strip().lower()


def _url(path: str) -> str:
    return f"{settings.saker_billing_api_url.rstrip('/')}{path}"


def _fetch_servers(email: str) -> list[dict[str, Any]]:
    last: Exception | None = None
    for attempt in range(2):
        try:
            response = httpx.get(_url("/api/internal/mcp/servers"), params={"email": email},
                                 headers={"X-Saker-Internal-Token": settings.saker_internal_token}, timeout=3.0)
            response.raise_for_status()
            return [s for s in response.json().get("servers", []) if isinstance(s, dict) and s.get("name")]
        except httpx.ConnectError as exc:  # never reached Saker Code: one quick second try
            last = exc
            if attempt == 0:
                time.sleep(RETRY_PAUSE_SECONDS / 4)
    raise last or McpBridgeError("Couldn't reach Saker Code.")


def servers(db: Session, username: str, *, fresh: bool = False) -> list[dict[str, Any]]:
    """The person's connected tool servers and their tools. Empty when unavailable; never raises.

    When Saker Code can't be reached, the last list that worked (up to six hours old) is used, so a brief outage
    doesn't make every connected app disappear from a task."""
    if not enabled():
        return []
    email = _email(db, username)
    if not email:
        return []
    hit = _cache.get(email)
    if hit and hit[0] > time.monotonic() and not fresh:
        return hit[1]
    try:
        found = _fetch_servers(email)
    except Exception as exc:  # noqa: BLE001 - tool servers are optional; never break task creation
        good = _last_good.get(email)
        if good and time.monotonic() - good[0] < STALE_SECONDS:
            logger.warning("Tool server lookup failed (%s); using the last list that worked", type(exc).__name__)
            return good[1]
        logger.warning("Tool server lookup failed: %s", type(exc).__name__)
        return []
    _cache[email] = (time.monotonic() + CACHE_SECONDS, found)
    _last_good[email] = (time.monotonic(), found)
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


def result_text(result: Any) -> str:
    """An MCP tool result as text the agent reads well: the text parts, then any structured data."""
    if not isinstance(result, dict):
        return result if isinstance(result, str) else json.dumps(result, default=str, ensure_ascii=False)
    parts: list[str] = []
    for block in result.get("content") or []:
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        if kind == "text" and str(block.get("text") or "").strip():
            parts.append(str(block["text"]).strip())
        elif kind == "resource" and isinstance(block.get("resource"), dict):
            res = block["resource"]
            if res.get("text"):
                parts.append(f"[{res.get('uri') or 'resource'}]\n{str(res['text']).strip()}")
            else:
                parts.append(f"[file: {res.get('uri') or 'attached'}]")
        elif kind == "resource_link":
            parts.append(f"[link: {block.get('name') or ''} {block.get('uri') or ''}]".replace("  ", " "))
        elif kind == "image":
            parts.append("[image returned by the app: attached below when it's a picture you can see]")
        elif kind == "audio":
            parts.append("[audio returned by the app]")
    structured = result.get("structuredContent")
    if structured is not None and not parts:
        parts.append(json.dumps(structured, default=str, ensure_ascii=False, indent=1))
    if not parts:
        rest = {k: v for k, v in result.items() if k not in {"content", "isError", "_meta"}}
        if not rest:
            return "The tool ran and returned nothing."
        parts.append(json.dumps(rest, default=str, ensure_ascii=False))
    text = "\n\n".join(parts)
    return text if len(text) <= MAX_RESULT_TEXT else text[:MAX_RESULT_TEXT] + "\n…(cut: ask for less, e.g. a filter or a smaller page)"


IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
MAX_IMAGE_BASE64 = 4_500_000  # the model accepts up to 5 MB per image


def result_image(result: Any) -> dict[str, str] | None:
    """The first picture an app returned (a chart, a design frame, a screenshot), so the agent can look at it."""
    if not isinstance(result, dict):
        return None
    for block in result.get("content") or []:
        if not isinstance(block, dict) or block.get("type") != "image":
            continue
        media = str(block.get("mimeType") or "").lower()
        data = str(block.get("data") or "")
        if media in IMAGE_TYPES and 0 < len(data) <= MAX_IMAGE_BASE64 and re.fullmatch(r"[A-Za-z0-9+/=\s]+", data[:2000]):
            return {"media_type": media, "data": re.sub(r"\s+", "", data)}
    return None


def _app_error(server_name: str, out: dict[str, Any]) -> str:
    said = result_text(out.get("result")).strip() if isinstance(out.get("result"), dict) else ""
    if said and said != "The tool ran and returned nothing.":
        return f"{display_name(server_name)} said: {said[:1500]}"
    return str(out.get("error") or "The tool call failed.")


def call(db: Session, username: str, server_name: str, tool: str, arguments: dict[str, Any], *,
         allow_write: bool) -> dict[str, Any]:
    email = _email(db, username)
    if not enabled() or not email:
        raise McpBridgeError("Tool servers aren't available for this account.")
    payload = {"email": email, "server": server_name, "tool": tool, "arguments": arguments, "allow_write": allow_write}
    out: dict[str, Any] | None = None
    for attempt in range(2):
        last = attempt == 1
        try:
            response = httpx.post(_url("/api/internal/mcp/call"), json=payload,
                                  headers={"X-Saker-Internal-Token": settings.saker_internal_token}, timeout=90.0)
        except httpx.ConnectError as exc:  # the request never left: safe to send again, even for a change
            if last:
                raise McpBridgeError("Couldn't reach Saker Code to run the tool. Try again in a minute.") from exc
            time.sleep(RETRY_PAUSE_SECONDS)
            continue
        except httpx.TimeoutException as exc:
            raise McpBridgeError(f"{display_name(server_name)} took too long to answer. Try a smaller request"
                                 + ("." if allow_write else ", or try again.")
                                 + (" It may still have made the change, so check before trying again." if allow_write else "")) from exc
        except httpx.HTTPError as exc:
            raise McpBridgeError("Couldn't reach Saker Code to run the tool.") from exc
        if response.status_code in BUSY and not allow_write and not last:
            time.sleep(RETRY_PAUSE_SECONDS)
            continue
        if response.status_code >= 400:
            raise McpBridgeError("Saker Code couldn't run the tool right now. Try again in a minute.")
        try:
            out = response.json()
        except ValueError as exc:
            raise McpBridgeError("Saker Code sent back something unreadable.") from exc
        break
    out = out if isinstance(out, dict) else {}
    if out.get("auth_required"):
        raise McpSignInNeeded(server_name)
    if not out.get("ok"):
        raise McpBridgeError(_app_error(server_name, out))
    return {"server": server_name, "tool": tool, "arguments": arguments, "result": out.get("result"),
            "text": result_text(out.get("result")), "image": result_image(out.get("result")),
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
