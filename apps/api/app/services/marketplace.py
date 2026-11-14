from __future__ import annotations

from typing import Any

# First-party Kernel catalog. Third-party installs require signed packages + review (not silently claimed).
PLUGIN_CATALOG: list[dict[str, Any]] = [
    {
        "id": "kernel.rules-pack",
        "name": "Kernel Rules Pack",
        "kind": "plugin",
        "publisher": "Kernel AI",
        "description": "Starter project rules templates for Python, TypeScript, and FastAPI services.",
        "version": "0.1.0",
        "scopes": ["user", "workspace"],
        "verified": True,
        "installable": True,
    },
    {
        "id": "kernel.skills-coding",
        "name": "Coding Skills Bundle",
        "kind": "skill-pack",
        "publisher": "Kernel AI",
        "description": "Skills for code review, test generation, and refactor checklists (SKILL.md).",
        "version": "0.1.0",
        "scopes": ["user", "workspace"],
        "verified": True,
        "installable": True,
    },
    {
        "id": "kernel.mcp-github",
        "name": "GitHub MCP Connector",
        "kind": "mcp",
        "publisher": "Kernel AI",
        "description": "Connect GitHub tools via MCP when OAuth is configured. Tokens stay server-side.",
        "version": "0.1.0",
        "scopes": ["user", "team"],
        "verified": True,
        "installable": False,
        "requires": ["GITHUB_CLIENT_ID"],
        "note": "Install enabled only after GitHub OAuth credentials are configured.",
    },
    {
        "id": "kernel.agent-devops",
        "name": "DevOps Agent Skill",
        "kind": "skill",
        "publisher": "Kernel AI",
        "description": "Skill for CI diagnosis, Dockerfile review, and Railway deploy checklists.",
        "version": "0.1.0",
        "scopes": ["user", "workspace"],
        "verified": True,
        "installable": True,
    },
]

# User installs are persisted in-memory per process for now; production will use DB.
_INSTALLS: dict[str, set[str]] = {}


def list_catalog(kind: str | None = None) -> list[dict[str, Any]]:
    items = PLUGIN_CATALOG
    if kind:
        items = [i for i in items if i["kind"] == kind or (kind == "plugin" and i["kind"] in {"plugin", "skill-pack"})]
    return [dict(i) for i in items]


def installed_for(user_id: str) -> list[str]:
    return sorted(_INSTALLS.get(user_id, set()))


def install(user_id: str, plugin_id: str) -> dict[str, Any]:
    item = next((p for p in PLUGIN_CATALOG if p["id"] == plugin_id), None)
    if not item:
        raise KeyError("Plugin not found")
    if not item.get("installable"):
        raise PermissionError(item.get("note") or "Plugin not installable yet")
    _INSTALLS.setdefault(user_id, set()).add(plugin_id)
    return {"installed": True, "plugin": item}


def uninstall(user_id: str, plugin_id: str) -> dict[str, Any]:
    _INSTALLS.setdefault(user_id, set()).discard(plugin_id)
    return {"installed": False, "plugin_id": plugin_id}
