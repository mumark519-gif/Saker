"""Saved credential verification never exposes or resurrects a connection."""

import pytest
from billing_support import grant_paid_code
from test_finance_api import _auth

from app.database import SessionLocal
from app.models import ConnectorInstallation


def configured(client):
    owner, headers = _auth(client)
    grant_paid_code(client, headers)
    response = client.post("/api/v1/connectors/github/install", headers=headers, json={
        "config": {"access_token": "saved-fixture-token", "repository": "falcon/test"},
    })
    assert response.status_code == 200
    return owner, headers


def test_saved_verification_reuses_encrypted_token_and_invalidates_old_approvals(client, monkeypatch):
    calls = []

    class Provider:
        def __init__(self, **kwargs):
            assert kwargs["token"] == "saved-fixture-token"
            assert kwargs["repository"] == "falcon/test"

        def get_authenticated_user(self):
            calls.append("identity")
            return {"login": "fixture-owner", "id": 42}

        def execute(self, *args):
            pytest.fail("A reverified connection executed an old approval")

    monkeypatch.setattr("app.services.connector_service.GitHubClient", Provider)
    _, headers = configured(client)
    root = "/api/v1/connectors/github"
    verified = client.post(root + "/verify", headers=headers)
    assert verified.status_code == 200, verified.text
    assert verified.json()["connection_status"] == "connected"
    assert verified.json()["metadata"]["account_login"] == "fixture-owner"
    assert "saved-fixture-token" not in verified.text
    pending = client.post(root + "/actions", headers=headers, json={
        "operation": "create_issue", "parameters": {"repository": "falcon/test", "title": "Review"},
    }).json()
    assert client.post(root + "/verify", headers=headers).status_code == 200
    approved = client.post(root + f"/actions/{pending['id']}/approve", headers=headers)
    assert approved.json()["status"] == "failed"
    assert calls == ["identity", "identity"]


def test_saved_verification_failure_is_degraded_and_does_not_expose_provider_error(client, monkeypatch):
    class Provider:
        def __init__(self, **kwargs):
            pass

        def get_authenticated_user(self):
            raise RuntimeError("private-fixture-provider-detail saved-fixture-token")

    monkeypatch.setattr("app.services.connector_service.GitHubClient", Provider)
    _, headers = configured(client)
    root = "/api/v1/connectors/github"
    failed = client.post(root + "/verify", headers=headers)
    assert failed.status_code == 422
    assert "private-fixture-provider-detail" not in failed.text
    assert "saved-fixture-token" not in failed.text
    detail = client.get(root, headers=headers).json()
    assert detail["connection_status"] == "degraded"
    assert detail["metadata"] == {}


@pytest.mark.parametrize("change", ["disconnect", "replace"])
def test_slow_saved_verification_cannot_resurrect_or_overwrite_new_configuration(client, db_session, monkeypatch, change):
    owner, headers = configured(client)

    class Provider:
        def __init__(self, **kwargs):
            pass

        def get_authenticated_user(self):
            with SessionLocal() as other:
                row = other.query(ConnectorInstallation).filter_by(username=owner, connector_id="github").one()
                if change == "disconnect":
                    other.delete(row)
                else:
                    row.secret_blob = "replacement-encrypted-fixture"
                other.commit()
            return {"login": "old-identity", "id": 42}

    monkeypatch.setattr("app.services.connector_service.GitHubClient", Provider)
    response = client.post("/api/v1/connectors/github/verify", headers=headers)
    assert response.status_code == 409, response.text
    db_session.expire_all()
    row = db_session.query(ConnectorInstallation).filter_by(username=owner).first()
    if change == "disconnect":
        assert row is None
    else:
        assert row.secret_blob == "replacement-encrypted-fixture"
        assert row.status == "configured"


def test_saved_verification_requires_paid_owned_installation(client, monkeypatch):
    calls = []
    monkeypatch.setattr("app.services.connector_service.GitHubClient", lambda **kwargs: calls.append(True))
    _, headers = _auth(client)
    root = "/api/v1/connectors/github/verify"
    assert client.post(root, headers=headers).status_code == 403
    grant_paid_code(client, headers)
    assert client.post(root, headers=headers).status_code == 404
    assert calls == []
