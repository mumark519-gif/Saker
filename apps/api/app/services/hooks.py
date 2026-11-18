"""Project hooks — Claude Code–style pre/post tool hooks (Kernel-native JSON)."""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Any

from app.services.files import project_root

logger = logging.getLogger(__name__)


def hooks_path(project_id: uuid.UUID) -> Path:
    return project_root(project_id) / ".kernel" / "hooks.json"


def load_hooks(project_id: uuid.UUID) -> dict[str, Any]:
    path = hooks_path(project_id)
    if not path.exists():
        return {"pre_tool": [], "post_tool": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"pre_tool": [], "post_tool": [], "error": "invalid hooks.json"}
    if not isinstance(data, dict):
        return {"pre_tool": [], "post_tool": []}
    return {
        "pre_tool": list(data.get("pre_tool") or []),
        "post_tool": list(data.get("post_tool") or []),
    }


def _match(entry: dict[str, Any], tool_name: str) -> bool:
    matcher = str(entry.get("match") or entry.get("tool") or "*").strip()
    if matcher in {"*", ""}:
        return True
    names = [m.strip() for m in matcher.split("|") if m.strip()]
    return tool_name in names


def run_hook_phase(
    project_id: uuid.UUID,
    phase: str,
    tool_name: str,
    payload: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Evaluate matching hooks. Commands are recorded, not auto-executed on host (fail-closed)."""
    hooks = load_hooks(project_id)
    entries = list(hooks.get(phase) or [])
    fired: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if not _match(entry, tool_name):
            continue
        item = {
            "phase": phase,
            "tool": tool_name,
            "match": entry.get("match") or entry.get("tool") or "*",
            "command": entry.get("command"),
            "message": entry.get("message"),
            "block": bool(entry.get("block")),
            "payload": payload or {},
        }
        fired.append(item)
        if item["block"]:
            logger.info("hook block phase=%s tool=%s project=%s", phase, tool_name, project_id)
    return fired
