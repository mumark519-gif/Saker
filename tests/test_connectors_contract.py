import pytest
from billing_support import grant_paid_code
from test_finance_api import _auth


def test_connector_install_is_configuration_only_and_never_returns_secret(client):
    _, headers = _auth(client)
    response = client.post(
        "/api/v1/connectors/github/install", headers=headers, json={"config": {"access_token": "test-secret"}}
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "configured"
    detail = client.get("/api/v1/connectors/github", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["connection_status"] == "configured"
    assert "test-secret" not in detail.text
    assert body["connector"]["implementation_status"] == "live_pat"


def test_verified_github_read_and_approval_gated_write_actions(client, db_session, monkeypatch):
    executions = []

    class FakeGitHubClient:
        def __init__(self, **kwargs):
            self.token = kwargs.get("token")

        def get_authenticated_user(self):
            assert self.token == "test-github-token"
            return {"login": "falcon-tester", "id": 42}

        def execute(self, operation, parameters):
            executions.append(operation)
            return {"operation": operation, "parameters": parameters, "observed": True}

    monkeypatch.setattr("app.services.connector_service.GitHubClient", FakeGitHubClient)
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    connected = client.post(
        "/api/v1/connectors/github/connect",
        headers=headers,
        json={"access_token": "test-github-token", "repository": "falcon/test"},
    )
    assert connected.status_code == 200, connected.text
    assert connected.json()["status"] == "connected"
    assert connected.json()["metadata"]["account_login"] == "falcon-tester"
    assert "test-github-token" not in connected.text

    read = client.post(
        "/api/v1/connectors/github/actions",
        headers=headers,
        json={"operation": "inspect_repository", "parameters": {}},
    )
    assert read.status_code == 201, read.text
    assert read.json()["status"] == "completed"

    write = client.post(
        "/api/v1/connectors/github/actions",
        headers=headers,
        json={
            "operation": "create_issue",
            "parameters": {"repository": "falcon/test", "title": "Verified issue"},
        },
    )
    assert write.status_code == 201
    pending = write.json()
    assert pending["status"] == "pending_approval"
    assert pending["result"] is None
    assert executions == ["inspect_repository"]
    _, outsider = _auth(client)
    denied = client.post(f"/api/v1/connectors/github/actions/{pending['id']}/approve", headers=outsider)
    assert denied.status_code == 404
    assert client.get("/api/v1/connectors/github/actions", headers=outsider).json()["actions"] == []
    assert executions == ["inspect_repository"]
    owner_history = client.get("/api/v1/connectors/github/actions", headers=headers).json()["actions"]
    assert next(item for item in owner_history if item["id"] == pending["id"])["status"] == "pending_approval"
    approved = client.post(f"/api/v1/connectors/github/actions/{pending['id']}/approve", headers=headers)
    assert approved.status_code == 200
    assert approved.json()["status"] == "completed"
    assert approved.json()["result"]["observed"] is True
    assert client.post(f"/api/v1/connectors/github/actions/{pending['id']}/approve", headers=headers).status_code == 409
    assert executions == ["inspect_repository", "create_issue"]

    history = client.get("/api/v1/connectors/github/actions", headers=headers).json()["actions"]
    assert [item["operation"] for item in history[:2]] == ["create_issue", "inspect_repository"]
    assert "test-github-token" not in str(history)


def test_github_actions_reject_credentials_and_unverified_install(client):
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    client.post(
        "/api/v1/connectors/github/install",
        headers=headers,
        json={"config": {"access_token": "only-configured"}},
    )
    unverified = client.post(
        "/api/v1/connectors/github/actions",
        headers=headers,
        json={"operation": "inspect_repository", "parameters": {}},
    )
    assert unverified.status_code == 422

    # Validation happens before any provider call and secrets never enter action history.
    credential = client.post(
        "/api/v1/connectors/github/actions",
        headers=headers,
        json={
            "operation": "inspect_repository",
            "parameters": {"headers": {"Authorization": "Bearer bad"}},
        },
    )
    assert credential.status_code == 422


@pytest.mark.parametrize("change", ["reconnect", "configure", "disconnect", "legacy"])
def test_github_approval_never_substitutes_changed_connection(client, db_session, monkeypatch, change):
    from app.models import ConnectorAction

    executions = []

    class GitHubClientDouble:
        def __init__(self, **kwargs):
            self.token = kwargs["token"]

        def get_authenticated_user(self):
            return {"login": "first" if self.token == "first-token" else "replacement", "id": 42}

        def execute(self, operation, parameters):
            executions.append((self.token, operation))
            return {"observed": True}

    monkeypatch.setattr("app.services.connector_service.GitHubClient", GitHubClientDouble)
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    root = "/api/v1/connectors/github"
    assert client.post(root + "/connect", headers=headers, json={"access_token": "first-token"}).status_code == 200
    pending = client.post(root + "/actions", headers=headers, json={
        "operation": "create_issue", "parameters": {"repository": "falcon/test", "title": "Review me"},
    }).json()
    assert pending["status"] == "pending_approval"
    assert "connection_binding" not in pending
    row = db_session.get(ConnectorAction, pending["id"])
    assert len(row.connection_binding) == 64
    if change == "legacy":
        row.connection_binding = None
        db_session.commit()
    elif change == "configure":
        assert client.post(root + "/install", headers=headers, json={"config": {"access_token": "replacement-token"}}).status_code == 200
        detail = client.get(root, headers=headers).json()
        assert detail["connection_status"] == "configured"
        assert detail["metadata"] == {}
    else:
        if change == "disconnect":
            assert client.delete(root, headers=headers).status_code == 200
        assert client.post(root + "/connect", headers=headers, json={"access_token": "replacement-token"}).status_code == 200
    result = client.post(root + f"/actions/{pending['id']}/approve", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "failed"
    assert "new action" in result.json()["error"]
    assert result.json()["result"] is None
    assert executions == []
    assert client.post(root + f"/actions/{pending['id']}/approve", headers=headers).status_code == 409
    assert "first-token" not in result.text and "replacement-token" not in result.text


@pytest.mark.parametrize("connector_id", ["github", "slack"])
def test_legacy_connected_records_do_not_fabricate_verification_or_expose_metadata(client, db_session, connector_id):
    from app.models import ConnectorInstallation

    owner, headers = _auth(client)
    row = ConnectorInstallation(id="legacy-connection", username=owner, connector_id=connector_id,
        status="connected", secret_blob="opaque-legacy-fixture", metadata_json={"token": "private-legacy-fixture"})
    db_session.add(row)
    db_session.commit()
    root = "/api/v1/connectors"
    detail = client.get(root + "/" + connector_id, headers=headers)
    assert detail.json()["connection_status"] == "configured"
    assert detail.json()["metadata"] == {}
    catalog = client.get(root, headers=headers)
    item = next(item for item in catalog.json()["connectors"] if item["id"] == connector_id)
    assert item["connection_status"] == "configured" and item["metadata"] == {}
    assert "private-legacy-fixture" not in detail.text + catalog.text
    db_session.refresh(row)
    assert row.status == "connected", "Reading state must not silently rewrite historical records"


def test_catalog_only_without_install_is_distinct_from_available_live_connector(client):
    _, headers = _auth(client)
    items = {item["id"]: item for item in client.get("/api/v1/connectors", headers=headers).json()["connectors"]}
    assert items["slack"]["connection_status"] == "catalog_only"
    assert items["github"]["connection_status"] == "available"


@pytest.mark.parametrize("receipt", ["missing_time", "invalid_time", "naive_time", "future_time", "missing_account"])
def test_github_requires_valid_identity_receipt_before_client_construction(monkeypatch, receipt):
    from datetime import datetime, timedelta, timezone

    from app.models import ConnectorInstallation
    from app.services.connector_service import _github_client, connection_summary

    metadata = {"account_login": "fixture-owner", "verified_at": datetime.now(timezone.utc).isoformat()}
    if receipt == "missing_time":
        metadata.pop("verified_at")
    elif receipt == "invalid_time":
        metadata["verified_at"] = "not-a-timestamp"
    elif receipt == "naive_time":
        metadata["verified_at"] = "2026-01-01T00:00:00"
    elif receipt == "future_time":
        metadata["verified_at"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    else:
        metadata.pop("account_login")
    row = ConnectorInstallation(id="receipt-fixture", username="owner", connector_id="github", status="connected",
                                secret_blob="opaque-fixture", metadata_json=metadata)
    assert connection_summary("github", row)["connection_status"] == "configured"
    with pytest.raises(ValueError, match="not connected and verified"):
        _github_client(row)
