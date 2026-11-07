"""Connector execution uses persisted paid access, independently of its UI."""

import pytest
from billing_support import grant_paid_code
from test_finance_api import _auth

from app.models import ConnectorAction, ConnectorInstallation, Subscription


@pytest.mark.parametrize("prefix", ["/v1", "/api/v1"])
def test_free_connector_connection_denied_before_provider_or_persistence(client, db_session, monkeypatch, prefix):
    _, headers = _auth(client)
    calls = []

    def forbidden(*args, **kwargs):
        calls.append(True)
        raise RuntimeError("Free connection reached the provider")

    monkeypatch.setattr("app.services.connector_service.GitHubClient", forbidden)
    response = client.post(prefix + "/connectors/github/connect", headers=headers,
                           json={"access_token": "fixture-not-a-real-token"})
    assert response.status_code == 403, response.text
    assert calls == []
    assert db_session.query(ConnectorInstallation).count() == 0
    assert db_session.query(ConnectorAction).count() == 0


@pytest.mark.parametrize("prefix", ["/v1", "/api/v1"])
def test_connector_downgrade_denies_execution_and_preserves_pending_approval_but_allows_disconnect(
    client, db_session, monkeypatch, prefix,
):
    calls = []

    class Provider:
        def __init__(self, **kwargs):
            pass

        def get_authenticated_user(self):
            return {"login": "fixture-owner", "id": 42}

        def execute(self, *args):
            calls.append(args)
            return {"observed": True}

    monkeypatch.setattr("app.services.connector_service.GitHubClient", Provider)
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    path = prefix + "/connectors/github"
    assert client.post(path + "/connect", headers=headers, json={"access_token": "fixture-token"}).status_code == 200
    pending = client.post(path + "/actions", headers=headers, json={
        "operation": "create_issue", "parameters": {"repository": "falcon/test", "title": "Reviewed"},
    }).json()
    db_session.query(Subscription).one().status = "past_due"
    db_session.commit()
    assert client.post(path + f"/actions/{pending['id']}/approve", headers=headers).status_code == 403
    assert client.post(path + "/actions", headers=headers, json={"operation": "inspect_repository"}).status_code == 403
    assert client.post(path + "/connect", headers=headers, json={"access_token": "replacement-token"}).status_code == 403
    db_session.expire_all()
    action = db_session.get(ConnectorAction, pending["id"])
    assert action.status == "pending_approval" and action.approved_at is None
    assert calls == []
    assert client.get(path + "/actions", headers=headers).json()["actions"][0]["id"] == pending["id"]
    assert client.delete(path, headers=headers).status_code == 200
    assert db_session.query(ConnectorInstallation).count() == 0
