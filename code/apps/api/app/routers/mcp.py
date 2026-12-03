from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import McpServer, User
from app.security import decrypt_secret, encrypt_secret
from app.services.audit import audit
from app.services.mcp_policy import (
    McpPolicyError,
    check_server_name,
    check_stdio_command,
    check_url,
    clean_env,
    clean_headers,
    plan_allows_mcp,
    policy_summary,
)
from app.services.mcp_runner import (
    call_mcp_tool,
    get_mcp_prompt,
    probe_server,
    read_mcp_resource,
)

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


class McpCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    transport: str = Field(default="stdio", pattern="^(stdio|sse|http)$")
    command: str | None = Field(default=None, max_length=2000)
    url: str | None = Field(default=None, max_length=2000)
    enabled: bool = True
    secrets: dict[str, str] | None = None


class McpUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    transport: str | None = Field(default=None, pattern="^(stdio|sse|http)$")
    command: str | None = Field(default=None, max_length=2000)
    url: str | None = Field(default=None, max_length=2000)
    enabled: bool | None = None
    secrets: dict[str, str] | None = None


UPGRADE_MESSAGE = "Tool servers come with the Pro plan and above. Upgrade to connect them."


def _require_plan(user: User) -> None:
    if not plan_allows_mcp(user.plan):
        raise HTTPException(status_code=403, detail=UPGRADE_MESSAGE)


def _owned(db: Session, server_id: uuid.UUID, user: User) -> McpServer:
    row = db.get(McpServer, server_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Tool server not found")
    return row


def _decode_secrets(row: McpServer) -> dict[str, str]:
    raw = getattr(row, "secrets_encrypted", None)
    if not raw:
        return {}
    try:
        data = json.loads(decrypt_secret(raw))
        return {str(k): str(v) for k, v in (data or {}).items()}
    except Exception:  # noqa: BLE001
        return {}


def _validate(
    db: Session,
    user: User,
    *,
    name: str,
    transport: str,
    command: str | None,
    url: str | None,
    secrets: dict[str, str] | None,
    exclude_id: uuid.UUID | None = None,
) -> str:
    """Check a full server configuration. Returns the cleaned name; raises 400 with a plain message."""
    try:
        name = check_server_name(name)
        if transport == "stdio":
            check_stdio_command(command or "")
            clean_env(secrets)
        else:
            check_url(url or "")
            clean_headers(secrets)
    except McpPolicyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    q = db.query(McpServer).filter(McpServer.user_id == user.id, McpServer.name == name)
    if exclude_id is not None:
        q = q.filter(McpServer.id != exclude_id)
    if q.first():
        raise HTTPException(status_code=400, detail=f"You already have a tool server called {name}.")
    return name


def _reset(row: McpServer, status: str = "disconnected") -> None:
    row.status = status
    row.tools = []
    row.resources = []
    row.prompts = []


def _out(row: McpServer) -> dict:
    return {
        "id": str(row.id),
        "name": row.name,
        "transport": row.transport,
        "command": row.command,
        "url": row.url,
        "enabled": row.enabled,
        "status": row.status,
        "tools": row.tools or [],
        "resources": getattr(row, "resources", None) or [],
        "prompts": getattr(row, "prompts", None) or [],
        "has_secrets": bool(getattr(row, "secrets_encrypted", None)),
        # Names only, never values.
        "secret_names": sorted(_decode_secrets(row).keys()),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/policy")
def mcp_policy(user: User = Depends(get_current_user)) -> dict:
    """What this Saker allows, so the app only offers options that will work."""
    return {**policy_summary(), "plan_allows": plan_allows_mcp(user.plan), "upgrade_message": UPGRADE_MESSAGE}


@router.get("/servers")
def list_servers(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    rows = db.query(McpServer).filter(McpServer.user_id == user.id).order_by(McpServer.created_at.desc()).all()
    return {"servers": [_out(r) for r in rows]}


@router.post("/servers")
def create_server(body: McpCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    _require_plan(user)
    count = db.query(McpServer).filter(McpServer.user_id == user.id).count()
    limit = get_settings().mcp_max_servers_per_user
    if count >= limit:
        raise HTTPException(status_code=400, detail=f"You can add up to {limit} tool servers. Remove one to add another.")
    name = _validate(
        db, user, name=body.name, transport=body.transport, command=body.command, url=body.url, secrets=body.secrets
    )
    row = McpServer(
        user_id=user.id,
        name=name,
        transport=body.transport,
        command=((body.command or "").strip() or None) if body.transport == "stdio" else None,
        url=((body.url or "").strip() or None) if body.transport != "stdio" else None,
        enabled=body.enabled,
        status="disconnected",
        tools=[],
        resources=[],
        prompts=[],
        secrets_encrypted=encrypt_secret(json.dumps(body.secrets)) if body.secrets else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(db, action="mcp.create", user_id=user.id, resource=str(row.id), meta={"name": name, "transport": row.transport})
    db.commit()
    return _out(row)


@router.patch("/servers/{server_id}")
def update_server(
    server_id: uuid.UUID,
    body: McpUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = _owned(db, server_id, user)
    connection_changed = any(v is not None for v in (body.transport, body.command, body.url, body.secrets))
    if connection_changed or body.name is not None or body.enabled:
        _require_plan(user)
    transport = body.transport or row.transport
    command = body.command if body.command is not None else row.command
    url = body.url if body.url is not None else row.url
    secrets = body.secrets if body.secrets is not None else _decode_secrets(row)
    if connection_changed or body.name is not None:
        row.name = _validate(
            db,
            user,
            name=body.name if body.name is not None else row.name,
            transport=transport,
            command=command,
            url=url,
            secrets=secrets,
            exclude_id=row.id,
        )
    if connection_changed:
        row.transport = transport
        row.command = ((command or "").strip() or None) if transport == "stdio" else None
        row.url = ((url or "").strip() or None) if transport != "stdio" else None
        if body.secrets is not None:
            row.secrets_encrypted = encrypt_secret(json.dumps(body.secrets)) if body.secrets else None
        # The old tool list belonged to the old connection; test again before agents use it.
        _reset(row)
    if body.enabled is not None:
        row.enabled = body.enabled
        if not body.enabled:
            _reset(row, "disabled")
        elif row.status == "disabled":
            row.status = "disconnected"
    if connection_changed:
        audit(db, action="mcp.update", user_id=user.id, resource=str(row.id), meta={"name": row.name, "transport": transport})
    db.commit()
    db.refresh(row)
    return _out(row)


@router.post("/servers/{server_id}/probe")
def probe_mcp_server(server_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Probe connectivity with a real transport handshake. Fail closed — never invent tools."""
    row = _owned(db, server_id, user)
    _require_plan(user)
    if not row.enabled:
        _reset(row, "disabled")
        db.commit()
        return {"status": "disabled", "tools": [], "resources": [], "prompts": [], "note": "This server is turned off."}
    result = probe_server(
        transport=row.transport,
        command=row.command,
        url=row.url,
        env=_decode_secrets(row) or None,
    )
    row.status = result.status
    row.tools = result.tools
    row.resources = result.resources or []
    row.prompts = result.prompts or []
    db.commit()
    return {
        "status": result.status,
        "tools": result.tools,
        "resources": result.resources or [],
        "prompts": result.prompts or [],
        "note": result.note,
        "server_info": result.server_info,
    }


class McpCallBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    arguments: dict = Field(default_factory=dict)


@router.post("/servers/{server_id}/call")
def call_mcp_server_tool(
    server_id: uuid.UUID,
    body: McpCallBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = _owned(db, server_id, user)
    _require_plan(user)
    if not row.enabled:
        raise HTTPException(status_code=400, detail="This server is turned off.")
    out = call_mcp_tool(
        transport=row.transport,
        command=row.command,
        url=row.url,
        tool_name=body.name,
        arguments=body.arguments or {},
        env=_decode_secrets(row) or None,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=502, detail=out.get("error") or "The tool call failed.")
    return out


class McpResourceBody(BaseModel):
    uri: str = Field(min_length=1, max_length=2000)


@router.post("/servers/{server_id}/resources/read")
def read_resource(
    server_id: uuid.UUID,
    body: McpResourceBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = _owned(db, server_id, user)
    _require_plan(user)
    if not row.enabled:
        raise HTTPException(status_code=400, detail="This server is turned off.")
    out = read_mcp_resource(
        transport=row.transport,
        command=row.command,
        url=row.url,
        uri=body.uri,
        env=_decode_secrets(row) or None,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=502, detail=out.get("error") or "Couldn't read that resource.")
    return out


class McpPromptBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    arguments: dict = Field(default_factory=dict)


@router.post("/servers/{server_id}/prompts/get")
def get_prompt(
    server_id: uuid.UUID,
    body: McpPromptBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = _owned(db, server_id, user)
    _require_plan(user)
    if not row.enabled:
        raise HTTPException(status_code=400, detail="This server is turned off.")
    out = get_mcp_prompt(
        transport=row.transport,
        command=row.command,
        url=row.url,
        name=body.name,
        arguments=body.arguments or {},
        env=_decode_secrets(row) or None,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=502, detail=out.get("error") or "Couldn't get that prompt.")
    return out


@router.delete("/servers/{server_id}")
def delete_server(server_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    row = _owned(db, server_id, user)
    audit(db, action="mcp.delete", user_id=user.id, resource=str(row.id), meta={"name": row.name})
    db.delete(row)
    db.commit()
    return {"ok": True}
