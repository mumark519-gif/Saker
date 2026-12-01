from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from app.config import ROOT

# First-party Kernel catalog. Third-party installs require signed packages + review (not silently claimed).
PLUGIN_CATALOG: list[dict[str, Any]] = [
    {
        "id": "kernel.bugbot",
        "name": "Kernel Bugbot",
        "kind": "skill",
        "publisher": "Falcon Build",
        "description": "Diff-first review skill for bugs, security risks, and missing tests.",
        "version": "0.1.0",
        "scopes": ["user", "workspace"],
        "verified": True,
        "installable": True,
    },
    {
        "id": "kernel.rules-pack",
        "name": "Kernel Rules Pack",
        "kind": "plugin",
        "publisher": "Falcon Build",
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
        "publisher": "Falcon Build",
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
        "publisher": "Falcon Build",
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
        "publisher": "Falcon Build",
        "description": "Skill for CI diagnosis, Dockerfile review, and Railway deploy checklists.",
        "version": "0.1.0",
        "scopes": ["user", "workspace"],
        "verified": True,
        "installable": True,
    },
]

_LOCK = threading.Lock()
_INSTALLS: dict[str, set[str]] = {}


def _installs_path() -> Path:
    data_dir = ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "marketplace_installs.json"


def _load_installs() -> None:
    global _INSTALLS  # noqa: PLW0603
    path = _installs_path()
    if not path.is_file():
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return
    if not isinstance(raw, dict):
        return
    loaded: dict[str, set[str]] = {}
    for uid, ids in raw.items():
        if isinstance(ids, list):
            loaded[str(uid)] = {str(x) for x in ids}
    _INSTALLS = loaded


def _save_installs() -> None:
    path = _installs_path()
    payload = {uid: sorted(ids) for uid, ids in _INSTALLS.items()}
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


_load_installs()


def list_catalog(kind: str | None = None) -> list[dict[str, Any]]:
    from app.config import get_settings

    settings = get_settings()
    oauth_ok = bool(settings.github_client_id and settings.github_client_secret)
    items = PLUGIN_CATALOG
    if kind:
        items = [i for i in items if i["kind"] == kind or (kind == "plugin" and i["kind"] in {"plugin", "skill-pack"})]
    out: list[dict[str, Any]] = []
    for raw in items:
        item = dict(raw)
        if item.get("id") == "kernel.mcp-github":
            item["installable"] = oauth_ok
            item["note"] = (
                "GitHub OAuth configured — installable."
                if oauth_ok
                else "Install enabled only after GitHub OAuth credentials are configured."
            )
        out.append(item)
    return out


def installed_for(user_id: str) -> list[str]:
    return sorted(_INSTALLS.get(user_id, set()))


PACK_SKILLS: dict[str, list[tuple[str, str | None]]] = {
    "kernel.bugbot": [
        ("bugbot", None),
    ],
    "kernel.skills-coding": [
        ("code-review", None),
        ("test-gen", None),
    ],
    "kernel.agent-devops": [
        (
            "devops",
            "# devops\n\n> CI, Dockerfile, and deploy checklist skill.\n\n## Steps\n1. Inspect CI/Docker/deploy config.\n2. Diagnose failures with tools.\n3. Propose minimal verified fixes.\n",
        ),
    ],
    "kernel.rules-pack": [],
}


def materialize_to_project(project_id: str, plugin_id: str) -> dict[str, Any]:
    """Write pack contents into a project's .kernel/ tree. Honest side-effect of install."""
    from uuid import UUID

    from app.services.skills import BUNDLED_SKILL_BODIES, write_project_skill
    from app.services.rules import write_rules_file
    from app.services.files import project_root

    pid = UUID(str(project_id))
    applied: list[str] = []
    if plugin_id == "kernel.rules-pack":
        root = project_root(pid)
        path = root / ".kernel" / "rules.md"
        if not path.is_file():
            write_rules_file(
                pid,
                "# Kernel rules\n\n- Prefer minimal diffs.\n- Never invent test success.\n- Keep secrets server-side.\n",
            )
            applied.append(".kernel/rules.md")
        else:
            applied.append(".kernel/rules.md (already present)")
    for name, body in PACK_SKILLS.get(plugin_id, []):
        content = body or BUNDLED_SKILL_BODIES.get(name) or f"# {name}\n\n> Installed skill.\n"
        write_project_skill(pid, name, content)
        applied.append(f".kernel/skills/{name}/SKILL.md")
    return {"plugin_id": plugin_id, "applied": applied}


def install(user_id: str, plugin_id: str, project_id: str | None = None) -> dict[str, Any]:
    item = next((p for p in PLUGIN_CATALOG if p["id"] == plugin_id), None)
    if not item:
        raise KeyError("Plugin not found")
    if not item.get("installable"):
        raise PermissionError(item.get("note") or "Plugin not installable yet")
    with _LOCK:
        _INSTALLS.setdefault(user_id, set()).add(plugin_id)
        try:
            _save_installs()
        except OSError as exc:
            _INSTALLS.get(user_id, set()).discard(plugin_id)
            raise OSError(f"Could not persist marketplace install: {exc}") from exc
    applied = None
    if project_id:
        applied = materialize_to_project(project_id, plugin_id)
    return {"installed": True, "plugin": item, "materialized": applied}


def uninstall(user_id: str, plugin_id: str) -> dict[str, Any]:
    with _LOCK:
        _INSTALLS.setdefault(user_id, set()).discard(plugin_id)
        try:
            _save_installs()
        except OSError as exc:
            raise OSError(f"Could not persist marketplace uninstall: {exc}") from exc
    return {"installed": False, "plugin_id": plugin_id}