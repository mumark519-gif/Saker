from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import AuditLogRecord, PluginInstallation
from app.plugins.builtin import BUILTIN_PLUGINS
from app.plugins.registry import list_plugins
from app.tools.tool_manager import execute_tool

router=APIRouter(prefix="/plugins",tags=["plugins"])


class PluginInput(BaseModel):
    text: str = Field(min_length=1, max_length=10000)


@router.get("")
def plugins(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"plugins": list_plugins(db, current_user)}


@router.put("/{plugin_id}/installation")
def install(plugin_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    manifest = BUILTIN_PLUGINS.get(plugin_id)
    if not manifest:
        raise HTTPException(404, "Plugin not found")
    row = db.get(PluginInstallation, (current_user, plugin_id))
    if row is None:
        row = PluginInstallation(username=current_user, plugin_id=plugin_id)
        db.add(row)
    row.enabled = 1
    row.installed_version = manifest["version"]
    row.updated_at = datetime.now(timezone.utc)
    db.add(AuditLogRecord(username=current_user, event="plugin.installed", details={
        "plugin_id": plugin_id, "version": manifest["version"], "permissions": manifest["permissions"],
    }))
    db.commit()
    return {"plugin": next(item for item in list_plugins(db, current_user) if item["id"] == plugin_id)}


@router.delete("/{plugin_id}/installation")
def uninstall(plugin_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    if plugin_id not in BUILTIN_PLUGINS:
        raise HTTPException(404, "Plugin not found")
    row = db.get(PluginInstallation, (current_user, plugin_id))
    if row:
        db.delete(row)
    db.add(AuditLogRecord(username=current_user, event="plugin.uninstalled", details={"plugin_id": plugin_id}))
    db.commit()
    return {"status": "uninstalled"}


@router.post("/{plugin_id}/invoke")
def invoke(plugin_id: str, body: PluginInput, current_user: str = Depends(get_current_user),
           db: Session = Depends(get_db)):
    manifest = BUILTIN_PLUGINS.get(plugin_id)
    if not manifest:
        raise HTTPException(404, "Plugin not found")
    row = db.get(PluginInstallation, (current_user, plugin_id))
    if not row or not row.enabled or row.installed_version != manifest["version"]:
        raise HTTPException(403, "Install the current plugin version before using it.")
    result = execute_tool(current_user, manifest["tool_id"], body.text)
    if result.get("status") not in {"success", "complete", "completed"}:
        raise HTTPException(409, "Plugin tool could not complete. Review installation and input.")
    return result
