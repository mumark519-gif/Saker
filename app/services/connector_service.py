from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.agents.github_client import GitHubClient
from app.connectors import BUILTIN_CONNECTORS
from app.enterprise.billing.service import require_feature
from app.models import AuditLogRecord, ConnectorAction, ConnectorInstallation
from app.platform.integration_security import decrypt_secret, encrypt_secret

GITHUB_READ_OPERATIONS = frozenset(
    {
        "get_authenticated_user",
        "inspect_repository",
        "list_branches",
        "read_file",
        "inspect_branch",
        "inspect_commit",
        "list_commits",
        "compare_commits",
        "read_pull_request",
        "list_pull_requests",
        "inspect_pull_request_files",
        "inspect_pull_request_diff",
        "inspect_pull_request_reviews",
        "list_pull_request_comments",
        "read_issue",
        "list_issues",
        "list_workflows",
        "inspect_workflow",
        "list_workflow_runs",
        "search_code",
        "search_issues",
    }
)
GITHUB_WRITE_OPERATIONS = frozenset(
    {
        "create_file",
        "update_file",
        "delete_file",
        "create_branch",
        "create_pull_request",
        "create_pull_request_comment",
        "submit_pull_request_review",
        "create_issue",
        "update_issue",
        "rerun_failed_job",
    }
)
GITHUB_OPERATIONS = GITHUB_READ_OPERATIONS | GITHUB_WRITE_OPERATIONS
SENSITIVE_PARAMETER_PARTS = ("token", "password", "secret", "credential", "authorization")


class ConnectionBindingError(ValueError):
    pass


def _contains_sensitive_parameter(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            any(part in str(key).casefold() for part in SENSITIVE_PARAMETER_PARTS)
            or _contains_sensitive_parameter(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_sensitive_parameter(item) for item in value)
    return False


def catalog():
    return [c.__dict__ for c in BUILTIN_CONNECTORS]


def discover_connected_connectors(db: Session, username: str) -> list[dict[str, Any]]:
    """Return only installations with current provider-verified identity evidence."""
    rows = {
        row.connector_id: row
        for row in db.query(ConnectorInstallation).populate_existing().filter_by(username=username).all()
    }
    discovered = []
    for connector in BUILTIN_CONNECTORS:
        summary = connection_summary(connector.id, rows.get(connector.id))
        if connector.implementation_status == "catalog_only" or summary["connection_status"] != "connected":
            continue
        discovered.append({
            "id": connector.id,
            "name": connector.name,
            "description": connector.description,
            "category": connector.category,
            "connection_status": "connected",
        })
    return discovered


def connection_summary(connector_id: str, row: ConnectorInstallation | None) -> dict[str, Any]:
    """Read-only reality check shared by displays and execution admission.

    An installation status from an older catalog is not provider verification.
    Connected means a stored identity check, not current provider health.
    """
    connector = next((item for item in BUILTIN_CONNECTORS if item.id == connector_id), None)
    result = {"installed": row is not None, "connection_status": "available", "metadata": {}}
    if row is None:
        if connector is None or connector.implementation_status == "catalog_only":
            result["connection_status"] = "catalog_only"
        return result
    result["connection_status"] = "configured"
    if row.status in {"revoked", "degraded"}:
        result["connection_status"] = row.status
        return result
    if row.connector_id != connector_id or connector_id != "github" or row.status != "connected" or not row.secret_blob:
        return result
    metadata = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    try:
        checked_at = datetime.fromisoformat(str(metadata.get("verified_at") or "").replace("Z", "+00:00"))
        if checked_at.tzinfo is None or checked_at > datetime.now(timezone.utc):
            return result
    except (ValueError, TypeError):
        return result
    if not isinstance(metadata.get("account_login"), str) or not metadata["account_login"].strip():
        return result
    result["connection_status"] = "connected"
    result["metadata"] = {key: metadata[key] for key in (
        "account_login", "account_id", "repository", "api_url", "verified_at"
    ) if key in metadata}
    return result


def install(db: Session, username: str, connector_id: str, config: dict) -> ConnectorInstallation:
    connector = next((c for c in BUILTIN_CONNECTORS if c.id == connector_id), None)
    if not connector:
        raise ValueError("Unknown connector")
    if connector.implementation_status == "catalog_only":
        raise PermissionError(
            f"{connector.name} is listed in the catalog only. "
            "Falcon will not store credentials for a connector that has no live authentication or action path."
        )
    row = db.query(ConnectorInstallation).filter_by(username=username, connector_id=connector_id).first()
    if not row:
        row = ConnectorInstallation(
            id=uuid4().hex,
            username=username,
            connector_id=connector_id,
            status="configured",
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
    # Credentials are encrypted at rest. Never return them from an API response.
    row.secret_blob = encrypt_secret(__import__("json").dumps(config, separators=(",", ":"))) if config else None
    # This endpoint stores encrypted configuration only.  It does not perform
    # an OAuth exchange or provider health check, so never claim a live link.
    row.status = "configured"
    # Configuration replacement invalidates any prior provider verification.
    row.metadata_json = {}
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def _audit(db: Session, username: str, event: str, connector_id: str, **details: Any) -> None:
    db.add(
        AuditLogRecord(
            username=username,
            event=event,
            details={"connector_id": connector_id, **details},
        )
    )


def _github_identity_metadata(token: str, repository: str | None) -> dict[str, Any]:
    if not token or len(token) > 500:
        raise ValueError("A valid GitHub personal access token is required.")
    client = GitHubClient(token=token, repository=repository, api_url="https://api.github.com", timeout=15)
    identity = client.get_authenticated_user()
    login = str(identity.get("login") or "").strip()
    if not login:
        raise ValueError("GitHub did not return an authenticated account.")
    return {"account_login": login, "account_id": identity.get("id"), "repository": repository,
            "api_url": "https://api.github.com", "verified_at": datetime.now(timezone.utc).isoformat()}


def connect_github(
    db: Session,
    username: str,
    *,
    access_token: str,
    repository: str | None = None,
) -> ConnectorInstallation:
    require_feature(db, username, "connectors")
    token = access_token.strip()
    repository = (repository or "").strip() or None
    metadata = _github_identity_metadata(token, repository)
    row = db.query(ConnectorInstallation).filter_by(username=username, connector_id="github").first()
    if not row:
        row = ConnectorInstallation(
            id=uuid4().hex,
            username=username,
            connector_id="github",
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
    row.secret_blob = encrypt_secret(
        json.dumps({"access_token": token, "repository": repository}, separators=(",", ":"))
    )
    row.metadata_json = metadata
    row.status = "connected"
    row.updated_at = datetime.now(timezone.utc)
    _audit(db, username, "connector.github.connected", "github", account_login=metadata["account_login"])
    db.commit()
    db.refresh(row)
    return row


def verify_saved_github(db: Session, username: str) -> ConnectorInstallation:
    """Recheck the owner's encrypted configuration without returning credentials.

    Conditional persistence prevents an in-flight check from resurrecting a
    disconnected installation or overwriting newer configuration.
    """
    require_feature(db, username, "connectors")
    row = _owned_installation(db, username, "github")
    installation_id, encrypted, previous_status = row.id, row.secret_blob, row.status
    failure = False
    try:
        config = json.loads(decrypt_secret(encrypted or ""))
        if not isinstance(config, dict) or not isinstance(config.get("access_token"), str):
            raise ValueError("Invalid saved configuration")
        token = config["access_token"].strip()
        repository = config.get("repository")
        if repository is not None and (not isinstance(repository, str) or len(repository) > 300):
            raise ValueError("Invalid saved repository")
        metadata = _github_identity_metadata(token, repository)
        # A new receipt deliberately invalidates outstanding connection-bound
        # approvals, even when the verified provider identity is unchanged.
        replacement = encrypt_secret(json.dumps({"access_token": token, "repository": repository}, separators=(",", ":")))
    except Exception:
        failure = True
        metadata, replacement = {}, encrypted
    require_feature(db, username, "connectors")
    changed = db.execute(update(ConnectorInstallation).where(
        ConnectorInstallation.id == installation_id, ConnectorInstallation.username == username,
        ConnectorInstallation.secret_blob == encrypted, ConnectorInstallation.status == previous_status,
    ).values(status="degraded" if failure else "connected", metadata_json=metadata,
             secret_blob=replacement, updated_at=datetime.now(timezone.utc)),
        execution_options={"synchronize_session": False}).rowcount
    if not changed:
        db.rollback()
        raise ValueError("Connection changed while verifying. Refresh and review the saved configuration.")
    _audit(db, username, "connector.github.verification_failed" if failure else "connector.github.verified", "github")
    db.commit()
    if failure:
        raise ValueError("Saved GitHub verification failed. Review permissions or reconnect.")
    db.refresh(row)
    return row


def _github_client(row: ConnectorInstallation) -> GitHubClient:
    if connection_summary("github", row)["connection_status"] != "connected":
        raise ValueError("GitHub is not connected and verified.")
    config = json.loads(decrypt_secret(row.secret_blob))
    return GitHubClient(
        token=str(config.get("access_token") or ""),
        repository=config.get("repository"),
        api_url="https://api.github.com",
        timeout=20,
    )


def download_github_archive(db: Session, username: str, repository: str, ref: str, max_bytes: int) -> bytes:
    """Use only the caller's verified GitHub connection for Code import."""
    installation = _owned_installation(db, username, "github")
    require_feature(db, username, "connectors")
    return _github_client(installation).download_repository_archive(repository, ref, max_bytes)


def _owned_installation(db: Session, username: str, connector_id: str) -> ConnectorInstallation:
    row = db.query(ConnectorInstallation).populate_existing().filter_by(username=username, connector_id=connector_id).first()
    if not row:
        raise ValueError("Connector is not installed.")
    return row


def _connection_binding(installation: ConnectorInstallation) -> str:
    """Bind approval to the installation and its encrypted credential snapshot.

    No raw credential or fingerprint is exposed through the public action API.
    Reconnecting, replacing configuration or deleting/recreating an installation
    requires a fresh action, even if it represents the same provider account.
    """
    snapshot = json.dumps([installation.id, installation.secret_blob], separators=(",", ":"))
    return hashlib.sha256(snapshot.encode("utf-8")).hexdigest()


def _owned_action(db: Session, username: str, action_id: str) -> ConnectorAction:
    row = (
        db.query(ConnectorAction).filter(ConnectorAction.id == action_id, ConnectorAction.username == username).first()
    )
    if not row:
        raise ValueError("Connector action was not found.")
    return row


def _execute_github_action(db: Session, action: ConnectorAction) -> ConnectorAction:
    try:
        installation = _owned_installation(db, action.username, "github")
        require_feature(db, action.username, "connectors")
        if not action.connection_binding or not hmac.compare_digest(
            action.connection_binding, _connection_binding(installation)
        ):
            raise ConnectionBindingError("Connection changed; create and review a new action.")
        action.result_json = _github_client(installation).execute(action.operation, dict(action.parameters_json or {}))
        action.status = "completed"
        action.error = None
    except ConnectionBindingError:
        action.status = "failed"
        action.error = "Connection changed or approval is unbound. Create and review a new action."
    except Exception as exc:
        action.status = "failed"
        action.error = f"GitHub operation failed ({type(exc).__name__}). Review connection permissions and parameters."
    action.completed_at = datetime.now(timezone.utc)
    _audit(
        db,
        action.username,
        "connector.github.action_completed" if action.status == "completed" else "connector.github.action_failed",
        "github",
        action_id=action.id,
        operation=action.operation,
    )
    db.commit()
    db.refresh(action)
    return action


def create_github_action(
    db: Session,
    username: str,
    operation: str,
    parameters: dict[str, Any],
) -> ConnectorAction:
    require_feature(db, username, "connectors")
    operation = operation.strip()
    if operation not in GITHUB_OPERATIONS:
        raise ValueError("Unsupported GitHub connector operation.")
    encoded = json.dumps(parameters or {}, default=str)
    if len(encoded.encode("utf-8")) > 64 * 1024:
        raise ValueError("GitHub operation parameters exceed the 64 KiB limit.")
    if _contains_sensitive_parameter(parameters or {}):
        raise ValueError("Credentials must not be supplied as operation parameters.")
    installation = _owned_installation(db, username, "github")
    _github_client(installation)
    action = ConnectorAction(
        id=uuid4().hex,
        username=username,
        connector_id="github",
        operation=operation,
        status="pending_approval" if operation in GITHUB_WRITE_OPERATIONS else "running",
        parameters_json=dict(parameters or {}),
        connection_binding=_connection_binding(installation),
        created_at=datetime.now(timezone.utc),
    )
    db.add(action)
    _audit(
        db,
        username,
        "connector.github.action_created",
        "github",
        action_id=action.id,
        operation=operation,
        approval_required=operation in GITHUB_WRITE_OPERATIONS,
    )
    db.commit()
    db.refresh(action)
    return action if operation in GITHUB_WRITE_OPERATIONS else _execute_github_action(db, action)


def approve_github_action(db: Session, username: str, action_id: str) -> ConnectorAction:
    _owned_action(db, username, action_id)
    require_feature(db, username, "connectors")
    approved_at = datetime.now(timezone.utc)
    claimed = db.execute(
        update(ConnectorAction)
        .where(
            ConnectorAction.id == action_id,
            ConnectorAction.username == username,
            ConnectorAction.connector_id == "github",
            ConnectorAction.status == "pending_approval",
        )
        .values(status="running", approved_at=approved_at)
    ).rowcount
    if not claimed:
        db.rollback()
        raise ValueError("Connector action is no longer awaiting approval.")
    db.commit()
    action = _owned_action(db, username, action_id)
    return _execute_github_action(db, action)


def list_connector_actions(db: Session, username: str, connector_id: str) -> list[ConnectorAction]:
    return (
        db.query(ConnectorAction)
        .filter(ConnectorAction.username == username, ConnectorAction.connector_id == connector_id)
        .order_by(ConnectorAction.created_at.desc())
        .limit(100)
        .all()
    )
