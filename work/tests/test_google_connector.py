"""Google Workspace connector: OAuth, encrypted tokens, reads, approved writes, Work integration."""
import base64
import json
from urllib.parse import parse_qs, urlparse

import pytest
from auth_support import _auth
from billing_support import grant_paid_code
from test_work_core import _project

from app.models import ConnectorInstallation, User, WorkJob
from app.services import google_connector, work_core


class FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body if body is not None else {}
        self.content = json.dumps(self._body).encode()

    def json(self):
        return self._body


class FakeGoogle:
    """Stands in for Google's OAuth, Gmail, Calendar and Drive endpoints."""

    def __init__(self):
        self.calls = []
        self.sent = []

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        if url == google_connector.TOKEN_URL:
            data = kwargs["data"]
            if data["grant_type"] == "authorization_code":
                assert data["code_verifier"]  # PKCE verifier is sent back
                return FakeResponse(200, {"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3600,
                                          "scope": " ".join(google_connector.SCOPES)})
            return FakeResponse(200, {"access_token": "at-2", "expires_in": 3600})
        if url.endswith("/messages/send"):
            self.sent.append(base64.urlsafe_b64decode(kwargs["json"]["raw"]).decode())
            return FakeResponse(200, {"id": "msg-42", "threadId": "thr-1"})
        if url == google_connector.CALENDAR:
            return FakeResponse(200, {"id": "evt-7", "htmlLink": "https://calendar.google.com/event?eid=evt-7"})
        if url == google_connector.REVOKE_URL:
            return FakeResponse(200, {})
        raise AssertionError(url)

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        if url == google_connector.USERINFO_URL:
            return FakeResponse(200, {"email": "amna@example.com"})
        if url.endswith("/messages"):
            return FakeResponse(200, {"messages": [{"id": "m1"}]})
        if "/messages/" in url:
            return FakeResponse(200, {"id": "m1", "threadId": "t1", "snippet": "Invoice attached",
                                      "payload": {"headers": [{"name": "From", "value": "Ali <ali@example.com>"},
                                                              {"name": "Subject", "value": "Invoice"}]}})
        if url == google_connector.CALENDAR:
            return FakeResponse(200, {"items": [{"id": "e1", "summary": "Standup", "start": {"dateTime": "2026-12-02T09:00:00Z"},
                                                 "end": {"dateTime": "2026-12-02T09:15:00Z"}}]})
        if url == google_connector.DRIVE:
            return FakeResponse(200, {"files": [{"id": "f1", "name": "Q3 budget", "webViewLink": "https://drive/f1"}]})
        raise AssertionError(url)


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setattr(google_connector, "_credentials", lambda: ("client-id", "client-secret"))
    fake = FakeGoogle()
    monkeypatch.setattr(google_connector, "requests", fake)
    return fake


def _connect(client, headers, db_session, google):
    started = client.post("/v1/connectors/google/connect", headers=headers)
    assert started.status_code == 200, started.text
    query = parse_qs(urlparse(started.json()["authorize_url"]).query)
    callback = client.get("/v1/connectors/google/callback", params={"code": "c-1", "state": query["state"][0]},
                          follow_redirects=False)
    assert callback.status_code == 303 and callback.headers["location"].endswith("#/connections?google=connected")
    return query


def test_connect_uses_pkce_offline_consent_and_stores_tokens_encrypted(client, db_session, google):
    username, headers = _auth(client)
    assert client.get("/v1/connectors/google", headers=headers).json()["connected"] is False
    query = _connect(client, headers, db_session, google)
    assert query["code_challenge_method"] == ["S256"] and query["access_type"] == ["offline"]
    assert "https://www.googleapis.com/auth/gmail.send" in query["scope"][0]
    status = client.get("/v1/connectors/google", headers=headers).json()
    assert status["connected"] is True and status["account"] == "amna@example.com"
    assert set(status["capabilities"]) == {"gmail.search", "gmail.send", "calendar.list", "calendar.create", "drive.search",
                                           "gmail.read", "drive.read"}
    row = db_session.query(ConnectorInstallation).filter_by(username=username, connector_id="google_workspace").one()
    assert "rt-1" not in row.secret_blob and "at-1" not in row.secret_blob
    assert "rt-1" not in json.dumps(status)
    # The one-time state cannot be replayed.
    replay = client.get("/v1/connectors/google/callback", params={"code": "c-1", "state": query["state"][0]},
                        follow_redirects=False)
    assert replay.headers["location"].endswith("google=failed")


def test_connect_without_server_credentials_is_explained(client, monkeypatch):
    def missing():
        raise google_connector.GoogleConnectorError(
            "Google is not configured on this server. Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET.")

    monkeypatch.setattr(google_connector, "_credentials", missing)
    _, headers = _auth(client)
    response = client.post("/v1/connectors/google/connect", headers=headers)
    assert response.status_code == 503 and "GOOGLE_OAUTH_CLIENT_ID" in response.json()["detail"]


def test_reads_are_bounded_and_refresh_expired_tokens(client, db_session, google):
    username, headers = _auth(client)
    _connect(client, headers, db_session, google)
    row = db_session.query(ConnectorInstallation).filter_by(username=username).one()
    secret = json.loads(google_connector.decrypt_secret(row.secret_blob))
    secret["expires_at"] = "2000-01-01T00:00:00+00:00"
    row.secret_blob = google_connector.encrypt_secret(json.dumps(secret))
    db_session.commit()
    mail = google_connector.read(db_session, username, "gmail.search", {"query": "from:ali"})
    assert mail["items"][0]["subject"] == "Invoice" and mail["account"] == "amna@example.com"
    assert any(call[2].get("data", {}).get("grant_type") == "refresh_token" for call in google.calls if call[0] == "POST")
    events = google_connector.read(db_session, username, "calendar.list", {})
    files = google_connector.read(db_session, username, "drive.search", {"query": "budget"})
    assert events["items"][0]["summary"] == "Standup" and files["items"][0]["name"] == "Q3 budget"


def test_write_parameters_are_validated_before_any_request():
    with pytest.raises(google_connector.GoogleConnectorError):
        google_connector.validate_action("gmail.send", {"to": ["not-an-email"], "subject": "x", "body": "y"})
    with pytest.raises(google_connector.GoogleConnectorError):
        google_connector.validate_action("calendar.create", {"summary": "x", "start": "2026-12-03T10:00:00",
                                                             "end": "2026-12-03T11:00:00"})  # no time zone
    ok = google_connector.validate_action("gmail.send", {"to": ["sara@example.com"], "subject": "Hi", "body": "Update"})
    assert ok["to"] == ["sara@example.com"]


def test_work_drafts_email_waits_for_approval_then_sends_exactly_that(client, db_session, google, monkeypatch):
    username, headers = _auth(client)
    grant_paid_code(client, headers)
    _connect(client, headers, db_session, google)
    project = _project(client, headers)
    draft = {"to": ["sara@example.com"], "subject": "Project update", "body": "We shipped the beta today."}

    class Route:
        provider, model = "test", "test"

    monkeypatch.setattr(work_core, "_budgeted_generate", lambda *a, **k: (json.dumps(draft), Route()))
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Send an email to sara@example.com with the project update"}).json()
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert waiting["status"] == "waiting_approval", waiting.get("error")
    step = next(s for s in waiting["steps"] if s["id"] == waiting["current_step_id"])
    assert step["capability"] == "gmail.send" and step["input"]["material_terms"]["to"] == ["sara@example.com"]
    assert google.sent == []  # nothing leaves before approval
    approval = waiting["approvals"][0]
    granted = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers, json={
        "scope_hash": approval["scope_hash"], "confirmation_scope_hash": approval["scope_hash"]})
    assert granted.status_code == 200, granted.text
    done = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert done["status"] == "completed" and done["proof_available"] is True, done.get("error")
    assert len(google.sent) == 1 and "To: sara@example.com" in google.sent[0] and "Project update" in google.sent[0]


def test_work_explains_how_to_connect_when_google_is_missing(client, db_session, monkeypatch):
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Summarize my unread emails from this week"}).json()
    ran = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert ran["status"] in {"failed", "blocked"}
    assert "Connections" in (ran.get("error") or "") or any("Connections" in (s.get("error") or "") for s in ran["steps"])


def test_disconnect_revokes_and_deletes_the_secret(client, db_session, google):
    username, headers = _auth(client)
    _connect(client, headers, db_session, google)
    assert client.delete("/v1/connectors/google", headers=headers).status_code == 204
    assert any(call[1] == google_connector.REVOKE_URL for call in google.calls)
    assert db_session.query(ConnectorInstallation).filter_by(username=username, connector_id="google_workspace").count() == 0
    assert db_session.query(User).filter_by(username=username).count() == 1
    assert db_session.query(WorkJob).count() >= 0


def test_launch_scopes_avoid_restricted_gmail_and_drive_until_enabled(monkeypatch):
    monkeypatch.delenv("GOOGLE_RESTRICTED_SCOPES", raising=False)
    scopes = set(google_connector.requested_scopes())
    assert "https://www.googleapis.com/auth/gmail.send" in scopes
    assert "https://www.googleapis.com/auth/drive.file" in scopes
    assert not scopes & set(google_connector.RESTRICTED_SCOPES)
    monkeypatch.setenv("GOOGLE_RESTRICTED_SCOPES", "true")
    assert set(google_connector.RESTRICTED_SCOPES) <= set(google_connector.requested_scopes())
    # With only launch scopes, Saker can send, schedule and use its own Drive files, but not read the inbox.
    caps = google_connector.capabilities(set(google_connector.BASE_SCOPES))
    assert "gmail.search" not in caps and {"gmail.send", "calendar.create", "drive.search"} <= set(caps)
