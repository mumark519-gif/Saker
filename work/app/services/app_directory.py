"""Find an app for the job, like Claude's connector directory.

When a task needs a service the person hasn't connected, Saker searches two places: Saker's own reviewed apps (one
click, the vendor's official server) and the public MCP Registry (community servers with a hosted address; the person
reviews the address before adding it). Saker shows the matches as cards with a Connect button. Connecting always
happens in the person's browser, signed in by them; Saker never connects anything on its own.
"""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger(__name__)

REGISTRY = "https://registry.modelcontextprotocol.io/v0/servers"
MAX_RESULTS = 5

SPEC = {
    "name": "find_app",
    "description": (
        "Find an app to connect when the task needs a service you don't have a tool for (a CRM, a store, a design "
        "tool, a database…). Searches Saker's reviewed apps and the public MCP directory, and shows the person cards "
        "with a Connect button. Use a few plain words (\"hubspot\", \"shopify orders\"). After calling it, tell the "
        "person what the app would let you do and stop: they connect it themselves, then ask again."),
    "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
}


@lru_cache(maxsize=1)
def catalog() -> list[dict[str, Any]]:
    """Saker's reviewed one-click apps (kept the same as frontend/src/lib/connectors.ts)."""
    return json.loads((Path(__file__).with_name("connector_catalog.json")).read_text())


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1]


def search_catalog(query: str) -> list[dict[str, Any]]:
    words = _words(query)
    if not words:
        return []
    scored = []
    for app in catalog():
        name = f"{app['id']} {app['name']}".lower()
        body = f"{app['blurb']} {app['category']}".lower()
        score = sum(3 for w in words if w in name) + sum(1 for w in words if w in body)
        if score:
            scored.append((score, app))
    if any(score >= 3 for score, _ in scored):  # an app named in the search: weak description matches are noise
        scored = [pair for pair in scored if pair[0] >= 3]
    scored.sort(key=lambda pair: -pair[0])
    return [{"source": "saker", "id": a["id"], "name": a["name"], "about": a["blurb"], "url": a["url"],
             "transport": a["transport"]} for _, a in scored[:MAX_RESULTS]]


def search_registry(query: str) -> list[dict[str, Any]]:
    """Community servers with a hosted https address (servers that only run on your own machine are skipped)."""
    try:
        response = httpx.get(REGISTRY, params={"search": query[:80], "limit": 30, "version": "latest"}, timeout=8.0,
                             headers={"Accept": "application/json", "User-Agent": "Saker"})
        response.raise_for_status()
        items = response.json().get("servers") or []
    except Exception as exc:  # noqa: BLE001 - the directory is optional
        log.info("MCP registry search failed (%s)", type(exc).__name__)
        return []
    found = []
    for item in items:
        server = (item or {}).get("server") or {}
        remote = next((r for r in server.get("remotes") or []
                       if str(r.get("url") or "").startswith("https://") and r.get("type") in {"streamable-http", "sse"}
                       and "{" not in str(r.get("url"))), None)
        if not remote:
            continue
        name = str(server.get("title") or server.get("name") or "").strip()
        found.append({"source": "directory", "id": str(server.get("name") or "")[:120], "name": name[:80],
                      "about": str(server.get("description") or "")[:200], "url": str(remote["url"])[:500],
                      "transport": "sse" if remote.get("type") == "sse" else "http"})
        if len(found) >= MAX_RESULTS:
            break
    return found


def find(query: str, connected: set[str] | None = None) -> list[dict[str, Any]]:
    connected = connected or set()
    ours = [a for a in search_catalog(query) if a["id"] not in connected]
    known = {a["url"] for a in ours}
    theirs = [a for a in search_registry(query) if a["url"] not in known] if len(ours) < MAX_RESULTS else []
    return (ours + theirs)[:MAX_RESULTS]


def run(query: str, connected: set[str] | None = None) -> tuple[str, dict]:
    apps = find(query, connected)
    if not apps:
        return (f"No app found for \"{query}\". Tell the person, and suggest another way (the browser, a file export).",
                {"summary": query[:80]})
    lines = [f"- {a['name']} ({'Saker reviewed, one click' if a['source'] == 'saker' else 'community, from the public MCP directory'}): {a['about']}"
             for a in apps]
    text = ("The person now sees these apps with a Connect button:\n" + "\n".join(lines)
            + "\nSay in a sentence what connecting the best one would let you do for this task, then stop and let them connect it.")
    return text, {"summary": query[:80], "apps": apps}
