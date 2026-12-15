"""Live search on X (Twitter), like Grok: real posts from people right now, with links to each post.

Grok runs the search on xAI's side: we call the Responses API (``/v1/responses``) with the ``x_search`` tool and
get back a written answer plus the posts it used. Needs ``XAI_API_KEY``; the model is ``XAI_SEARCH_MODEL``.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

import requests

from app.core.settings import settings

logger = logging.getLogger(__name__)

API_URL = os.getenv("XAI_API_BASE", "https://api.x.ai/v1").rstrip("/") + "/responses"
MODEL = os.getenv("XAI_SEARCH_MODEL", "grok-4.7")
TIMEOUT = 120
_POST_URL = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/[^\s)\]\"'>]+")


class XSearchError(RuntimeError):
    """Something went wrong; the message is safe to show."""


SPEC = {
    "name": "search_x",
    "description": (
        "Search X (Twitter) live: what people, companies and public figures are posting right now, reactions to news, "
        "trends, launches, outages and sentiment. Returns a short report with links to the posts it used. Use it for "
        "anything happening today or this week, or when the person asks what people are saying. Use web_search for "
        "facts from articles and official pages. Cite the post links you rely on."),
    "input_schema": {"type": "object", "properties": {
        "query": {"type": "string", "description": "What to look for, in plain words"},
        "days": {"type": "integer", "description": "Only posts from the last N days (1-30). Leave out for any time."},
        "handles": {"type": "array", "items": {"type": "string"},
                    "description": "Only posts from these accounts, without @ (up to 10)"},
        "exclude_handles": {"type": "array", "items": {"type": "string"},
                            "description": "Leave out posts from these accounts, without @ (up to 10)"},
        "images": {"type": "boolean", "description": "Also look at images in the posts"},
    }, "required": ["query"], "additionalProperties": False},
}


def available() -> bool:
    return bool(settings.xai_api_key)


def _handles(raw: Any) -> list[str]:
    out = []
    for h in raw or []:
        h = str(h).strip().lstrip("@")
        if re.fullmatch(r"[A-Za-z0-9_]{1,15}", h):
            out.append(h)
    return out[:10]


def build_request(query: str, *, days: int | None = None, handles: Any = None, exclude_handles: Any = None,
                  images: bool = False, today: date | None = None) -> dict:
    query = (query or "").strip()[:500]
    if not query:
        raise XSearchError("Search X for something specific.")
    tool: dict[str, Any] = {"type": "x_search"}
    allowed, excluded = _handles(handles), _handles(exclude_handles)
    if allowed:  # xAI doesn't allow both lists at once; only-these wins
        tool["allowed_x_handles"] = allowed
    elif excluded:
        tool["excluded_x_handles"] = excluded
    if days:
        days = max(1, min(30, int(days)))
        start = (today or datetime.now(timezone.utc).date()) - timedelta(days=days)
        tool["from_date"] = start.isoformat()
    if images:
        tool["enable_image_understanding"] = True
    return {
        "model": MODEL,
        "input": [{"role": "user", "content": (
            f"Search X for: {query}\n\nReport what the posts actually say: the main points, who is saying them "
            "(name and @handle), when, and how people are reacting. Quote short bits where wording matters. Say "
            "plainly if there's little on X about it. Link every post you use.")}],
        "tools": [tool],
    }


def _text(data: dict) -> str:
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"].strip()
    parts = []
    for item in data.get("output") or []:
        if item.get("type") != "message":
            continue
        for c in item.get("content") or []:
            if c.get("type") in {"output_text", "text"} and c.get("text"):
                parts.append(c["text"])
    return "\n".join(parts).strip()


def _posts(data: dict, text: str) -> list[str]:
    urls: list[str] = []
    for c in data.get("citations") or []:
        urls.append(c if isinstance(c, str) else str((c or {}).get("url") or ""))
    for item in data.get("output") or []:
        for c in item.get("content") or [] if isinstance(item, dict) else []:
            for a in c.get("annotations") or []:
                if a.get("url"):
                    urls.append(a["url"])
    urls += _POST_URL.findall(text)
    seen: list[str] = []
    for u in urls:
        u = u.rstrip(".,;")
        if u and u not in seen:
            seen.append(u)
    return seen[:20]


def search(query: str, **options: Any) -> dict:
    """Search X. Returns {"report", "posts": [url, ...], "posts_read"}."""
    if not available():
        raise XSearchError("X search isn't set up on this server yet (it needs an xAI API key).")
    body = build_request(query, **options)
    try:
        resp = requests.post(API_URL, json=body, timeout=TIMEOUT,
                             headers={"Authorization": f"Bearer {settings.xai_api_key}", "Content-Type": "application/json"})
    except requests.RequestException as exc:
        raise XSearchError("Couldn't reach X search. Try again in a moment.") from exc
    if resp.status_code == 401 or resp.status_code == 403:
        raise XSearchError("The xAI key was refused. Check XAI_API_KEY and that it has search access.")
    if resp.status_code == 429:
        raise XSearchError("X search is busy (rate limit). Try again in a minute.")
    if resp.status_code >= 400:
        logger.warning("x_search failed: %s %s", resp.status_code, resp.text[:300])
        raise XSearchError("X search didn't answer. Try again in a moment.")
    data = resp.json()
    text = _text(data)
    usage = ((data.get("usage") or {}).get("server_side_tool_usage_details") or {})
    return {"report": text or "Nothing came back from X for that.", "posts": _posts(data, text),
            "posts_read": int(usage.get("x_posts_fetched") or 0)}
