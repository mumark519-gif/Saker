from __future__ import annotations

from app.models import PluginInstallation
from app.plugins.builtin import BUILTIN_PLUGINS


def list_plugins(db, username: str) -> list[dict]:
    rows = {row.plugin_id: row for row in db.query(PluginInstallation).filter_by(username=username).all()}
    return [
        {**manifest, "enabled": bool(rows.get(plugin_id) and rows[plugin_id].enabled
                                     and rows[plugin_id].installed_version == manifest["version"]),
         "installed_version": rows[plugin_id].installed_version if plugin_id in rows else None}
        for plugin_id, manifest in BUILTIN_PLUGINS.items()
    ]
