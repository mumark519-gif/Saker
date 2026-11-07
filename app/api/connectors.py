from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.connectors import list_connectors
from app.database import get_db
from app.models import ConnectorAction, ConnectorInstallation
from app.services.connector_service import (
    approve_github_action,
    connect_github,
    connection_summary,
    create_github_action,
    install,
    list_connector_actions,
    verify_saved_github,
)

router = APIRouter(prefix="/connectors", tags=["connectors"])


class InstallRequest(BaseModel):
    config: dict = Field(default_factory=dict)


class GitHubConnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_token: str = Field(min_length=1, max_length=500)
    repository: str | None = Field(default=None, max_length=300)


class ConnectorOperationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: str = Field(min_length=1, max_length=100)
    parameters: dict[str, Any] = Field(default_factory=dict)


def _action_out(row: ConnectorAction) -> dict[str, Any]:
    return {
        "id": row.id,
        "connector_id": row.connector_id,
        "operation": row.operation,
        "status": row.status,
        "approval_required": row.status == "pending_approval",
        "parameters": row.parameters_json or {},
        "result": row.result_json,
        "error": row.error,
        "approved_at": row.approved_at,
        "created_at": row.created_at,
        "completed_at": row.completed_at,
    }


def _http_error(exc: Exception, *, status_code: int = 422) -> HTTPException:
    message = str(exc)
    if "not found" in message.casefold() or "not installed" in message.casefold():
        status_code = 404
    if "no longer awaiting" in message.casefold():
        status_code = 409
    if "changed while verifying" in message.casefold():
        status_code = 409
    return HTTPException(status_code, message)


@router.get("")
def get_connectors(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    installed = {
        row.connector_id: row for row in db.query(ConnectorInstallation).filter_by(username=current_user).all()
    }
    return {
        "connectors": [
            {
                **connector,
                **connection_summary(connector["id"], installed.get(connector["id"])),
            }
            for connector in list_connectors()
        ]
    }


@router.get("/{connector_id}")
def get_connector(
    connector_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = next((item for item in list_connectors() if item["id"] == connector_id), None)
    if not item:
        raise HTTPException(404, "Connector not found")
    row = db.query(ConnectorInstallation).filter_by(username=current_user, connector_id=connector_id).first()
    return {
        "connector": item,
        **connection_summary(connector_id, row),
    }


@router.post("/{connector_id}/install")
def install_connector(
    connector_id: str,
    body: InstallRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        row = install(db, current_user, connector_id, body.config)
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"id": row.id, "connector_id": row.connector_id, "status": row.status}


@router.post("/github/connect")
def verify_github_connection(
    body: GitHubConnectRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        row = connect_github(
            db,
            current_user,
            access_token=body.access_token,
            repository=body.repository,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            422,
            f"GitHub connection failed ({type(exc).__name__}). Verify the token and its permissions.",
        ) from exc
    return {
        "id": row.id,
        "connector_id": row.connector_id,
        "status": row.status,
        "metadata": row.metadata_json,
    }


@router.post("/github/verify")
def verify_saved_github_connection(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        row = verify_saved_github(db, current_user)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise _http_error(exc) from exc
    return {"id": row.id, "connector_id": row.connector_id, **connection_summary("github", row)}


@router.post("/github/actions", status_code=201)
def run_github_operation(
    body: ConnectorOperationRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return _action_out(create_github_action(db, current_user, body.operation, body.parameters))
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise _http_error(exc) from exc


@router.post("/github/actions/{action_id}/approve")
def approve_github_operation(
    action_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return _action_out(approve_github_action(db, current_user, action_id))
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise _http_error(exc) from exc


@router.get("/github/actions")
def github_action_history(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"actions": [_action_out(row) for row in list_connector_actions(db, current_user, "github")]}


@router.delete("/{connector_id}")
def disconnect(
    connector_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(ConnectorInstallation).filter_by(username=current_user, connector_id=connector_id).first()
    if not row:
        raise HTTPException(404, "Connector is not installed")
    db.delete(row)
    db.commit()
    return {"ok": True, "connector_id": connector_id}
