"""Talk to a saved MCP server with its keys and sign-in, used by both the API and the agent.

Adds the stored headers or environment variables, plus ``Authorization: Bearer`` from sign-in
(refreshed when it is about to expire). If the server still answers 401, the token is refreshed
once and the call retried; if that fails the server is marked as needing sign-in.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.models import McpServer
from app.security import decrypt_secret
from app.services import mcp_oauth
from app.services.mcp_runner import (
    McpProbeResult,
    call_mcp_tool,
    get_mcp_prompt,
    probe_server,
    read_mcp_resource,
)


def decode_secrets(row: McpServer) -> dict[str, str]:
    raw = getattr(row, "secrets_encrypted", None)
    if not raw:
        return {}
    try:
        data = json.loads(decrypt_secret(raw))
        return {str(k): str(v) for k, v in (data or {}).items()}
    except Exception:  # noqa: BLE001
        return {}


def connection_secrets(db: Session, row: McpServer, *, force_refresh: bool = False) -> dict[str, str] | None:
    secrets = decode_secrets(row)
    if row.transport in {"http", "sse"} and mcp_oauth.is_signed_in(row):
        token = mcp_oauth.access_token(row, force_refresh=force_refresh)
        db.commit()  # keep refreshed (rotated) tokens
        if token:
            secrets = {k: v for k, v in secrets.items() if k.lower() != "authorization"}
            secrets["Authorization"] = f"Bearer {token}"
    return secrets or None


def _with_retry(db: Session, row: McpServer, attempt: Callable[[dict[str, str] | None], Any], needs_auth: Callable[[Any], bool]) -> Any:
    out = attempt(connection_secrets(db, row))
    if needs_auth(out) and mcp_oauth.is_signed_in(row):
        out = attempt(connection_secrets(db, row, force_refresh=True))
    if needs_auth(out) and row.transport in {"http", "sse"} and not row.status == "disabled":
        row.status = "needs_auth"
        db.commit()
    return out


def probe(db: Session, row: McpServer) -> McpProbeResult:
    return _with_retry(
        db,
        row,
        lambda env: probe_server(transport=row.transport, command=row.command, url=row.url, env=env),
        lambda r: r.status == "needs_auth",
    )


def _needs_auth(out: dict[str, Any]) -> bool:
    return bool(out.get("auth_required"))


def call_tool(db: Session, row: McpServer, tool_name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    return _with_retry(
        db,
        row,
        lambda env: call_mcp_tool(
            transport=row.transport, command=row.command, url=row.url, tool_name=tool_name, arguments=arguments or {}, env=env
        ),
        _needs_auth,
    )


def read_resource(db: Session, row: McpServer, uri: str) -> dict[str, Any]:
    return _with_retry(
        db,
        row,
        lambda env: read_mcp_resource(transport=row.transport, command=row.command, url=row.url, uri=uri, env=env),
        _needs_auth,
    )


def get_prompt(db: Session, row: McpServer, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    return _with_retry(
        db,
        row,
        lambda env: get_mcp_prompt(
            transport=row.transport, command=row.command, url=row.url, name=name, arguments=arguments or {}, env=env
        ),
        _needs_auth,
    )
