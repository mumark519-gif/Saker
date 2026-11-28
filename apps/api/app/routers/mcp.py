from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import McpServer, User
from app.security import decrypt_secret, encrypt_secret
from app.services.mcp_runner import call_mcp_tool, get_mcp_prompt, probe_server, read_mcp_resource

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


class McpCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    transport: str = Field(default="stdio", pattern="^(stdio|sse|http)$")
    command: str | None = None
    url: str | None = None
    enabled: bool = True
    secrets: dict[str, str] | None = None


class McpUpdate(BaseModel):
    name: str | None = None
    transport: str | None = None
    command: str | None = None
    url: str | None = None
    enabled: bool | None = None
    secrets: dict[str, str] | None = None


def _decode_secrets(row: McpServer) -> dict[str, str]:
    raw = getattr(row, "secrets_encrypted", None)
    if not raw:
        return {}
    try:
        data = json.loads(decrypt_secret(raw))
        return {str(k): str(v) for k, v in (data or {}).items()}
    except Exception:  # noqa: BLE001
        return {}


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
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/servers")
def list_servers(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    rows = db.query(McpServer).filter(McpServer.user_id == user.id).order_by(McpServer.created_at.desc()).all()
    return {"servers": [_out(r) for r in rows]}


@router.post("/servers")
def create_server(body: McpCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    if body.transport == "stdio" and not (body.command or "").strip():
        raise HTTPException(status_code=400, detail="stdio transport requires a command")
    if body.transport in {"sse", "http"} and not (body.url or "").strip():
        raise HTTPException(status_code=400, detail="sse/http transport requires a url")
    secrets_blob = None
    if body.secrets:
        secrets_blob = encrypt_secret(json.dumps(body.secrets))
    row = McpServer(
        user_id=user.id,
        name=body.name.strip(),
        transport=body.transport,
        command=(body.command or "").strip() or None,
        url=(body.url or "").strip() or None,
        enabled=body.enabled,
        status="disconnected",
        tools=[],
        resources=[],
        prompts=[],
        secrets_encrypted=secrets_blob,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.patch("/servers/{server_id}")
def update_server(
    server_id: uuid.UUID,
    body: McpUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = db.get(McpServer, server_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="MCP server not found")
    if body.name is not None:
        row.name = body.name.strip()
    if body.transport is not None:
        row.transport = body.transport
    if body.command is not None:
        row.command = body.command.strip() or None
    if body.url is not None:
        row.url = body.url.strip() or None
    if body.enabled is not None:
        row.enabled = body.enabled
        if not body.enabled:
            row.status = "disabled"
    if body.secrets is not None:
        row.secrets_encrypted = encrypt_secret(json.dumps(body.secrets)) if body.secrets else None
    db.commit()
    db.refresh(row)
    return _out(row)


@router.post("/servers/{server_id}/probe")
def probe_mcp_server(server_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Probe connectivity with a real transport handshake. Fail closed — never invent tools."""
    row = db.get(McpServer, server_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="MCP server not found")
    if not row.enabled:
        row.status = "disabled"
        row.tools = []
        row.resources = []
        row.prompts = []
        db.commit()
        return {"status": "disabled", "tools": [], "resources": [], "prompts": [], "note": "Server disabled"}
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
    row = db.get(McpServer, server_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="MCP server not found")
    if not row.enabled:
        raise HTTPException(status_code=400, detail="Server disabled")
    out = call_mcp_tool(
        transport=row.transport,
        command=row.command,
        url=row.url,
        tool_name=body.name,
        arguments=body.arguments or {},
        env=_decode_secrets(row) or None,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=502, detail=out.get("error") or "MCP call failed")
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
    row = db.get(McpServer, server_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="MCP server not found")
    out = read_mcp_resource(
        transport=row.transport,
        command=row.command,
        url=row.url,
        uri=body.uri,
        env=_decode_secrets(row) or None,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=502, detail=out.get("error") or "MCP resource read failed")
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
    row = db.get(McpServer, server_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="MCP server not found")
    out = get_mcp_prompt(
        transport=row.transport,
        command=row.command,
        url=row.url,
        name=body.name,
        arguments=body.arguments or {},
        env=_decode_secrets(row) or None,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=502, detail=out.get("error") or "MCP prompt get failed")
    return out


@router.delete("/servers/{server_id}")
def delete_server(server_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    row = db.get(McpServer, server_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="MCP server not found")
    db.delete(row)
    db.commit()
    return {"ok": True}
