from __future__ import annotations

import re
from urllib.parse import urlsplit

from app.database import SessionLocal
from app.models import AuditLogRecord, PluginInstallation
from app.tools.tool_registry import registry

SOURCE_LINKS = {
    "id": "source-links", "name": "Source Links", "version": "1.0.0",
    "publisher": "Falcon", "description": "Extract web source links from supplied text for review.",
    "category": "Research", "permissions": ["Read text supplied to this tool"],
    "risk": "read_only", "tool_id": "plugin.source-links.extract", "requires_connection": False,
}
BUILTIN_PLUGINS = {SOURCE_LINKS["id"]: SOURCE_LINKS}


def _extract_links(*, username: str, query: str) -> dict:
    with SessionLocal() as db:
        installation = db.get(PluginInstallation, (username, SOURCE_LINKS["id"]))
        if (not installation or not installation.enabled
                or installation.installed_version != SOURCE_LINKS["version"]):
            return {"status": "blocked", "error": "Install the current Source Links plugin before using this tool."}
        if len(query) > 10_000:
            return {"status": "error", "error": "Input exceeds the Source Links limit."}
        links: list[str] = []
        seen: set[str] = set()
        for match in re.findall(r'https?://[^\s<>"\']+', query, flags=re.IGNORECASE):
            candidate = match.rstrip(".,;:)]}")
            try:
                parts = urlsplit(candidate)
            except ValueError:
                continue
            if parts.scheme.lower() not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
                continue
            if candidate not in seen:
                seen.add(candidate)
                links.append(candidate)
            if len(links) == 50:
                break
        db.add(AuditLogRecord(username=username, event="plugin.tool_invoked", details={
            "plugin_id": SOURCE_LINKS["id"], "version": SOURCE_LINKS["version"],
            "tool_id": SOURCE_LINKS["tool_id"], "link_count": len(links),
        }))
        db.commit()
        return {"status": "success", "output": {"links": links, "count": len(links)}}


def register_builtin_plugin_tools() -> None:
    if not registry.exists(SOURCE_LINKS["tool_id"]):
        registry.register(name=SOURCE_LINKS["tool_id"], description=SOURCE_LINKS["description"],
                          executor=_extract_links, requires_permission=False, retryable=False)
