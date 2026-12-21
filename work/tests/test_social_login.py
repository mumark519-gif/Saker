from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import HTTPException

from app.models import OAuthLoginState, SocialIdentity, User
from app.services import oauth_service
from app.services.security_service import consume_token, decrypt_secret, token_record


class _Response:
    def __init__(self, value, status_code=200):
        self.value = value
        self.status_code = status_code

    def json(self):
        return self.value


class _Google:
    def post(self, _url, **kwargs):
        assert kwargs["data"]["code_verifier"]
        return _Response({"access_token": "provider-token"})

    def get(self, _url, **_kwargs):
        return _Response({"sub": "google-123", "email": "social@example.com", "email_verified": True})


class _UnverifiedGoogle(_Google):
    def get(self, _url, **_kwargs):
        return _Response({"sub": "google-123", "email": "social@example.com", "email_verified": False})


class _Github(_Google):
    def get(self, url, **_kwargs):
        if url.endswith("/user/emails"):
            return _Response([{"email": "github@example.com", "primary": True, "verified": True}])
        return _Response({"id": 12345, "email": "github@example.com"})


def _settings():
    return SimpleNamespace(
        google_oauth_client_id="google-client",
        google_oauth_client_secret="google-secret",
        github_oauth_client_id=None,
        github_oauth_client_secret=None,
        oauth_callback_base_url="https://api.falcon.test",
        public_base_url="https://falcon.test",
    )


def test_google_oauth_pkce_verified_identity_and_state_replay(db_session, monkeypatch):
    monkeypatch.setattr(oauth_service, "settings", _settings())
    authorization_url = oauth_service.begin(db_session, "google", "/finance")
    query = parse_qs(urlparse(authorization_url).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["scope"] == ["openid email profile"]
    state = query["state"][0]
    stored = db_session.query(OAuthLoginState).one()
    assert decrypt_secret(stored.verifier_encrypted)
    assert state not in stored.state_hash

    ticket, return_to = oauth_service.complete(db_session, "google", "provider-code", state, session=_Google())
    assert return_to == "/finance"
    # A first Google sign-in creates the account, so its ticket is marked as a sign-up.
    assert consume_token(db_session, ticket, "oauth_session") is None
    assert consume_token(db_session, ticket, "oauth_signup").username
    user = db_session.query(User).filter_by(email="social@example.com").one()
    assert user.email_verified == 1
    assert db_session.query(SocialIdentity).filter_by(username=user.username, subject="google-123").count() == 1

    with pytest.raises(HTTPException, match="Invalid or expired OAuth state"):
        oauth_service.complete(db_session, "google", "provider-code", state, session=_Google())


def test_oauth_start_rejects_external_return_and_unconfigured_provider(db_session, monkeypatch):
    monkeypatch.setattr(oauth_service, "settings", _settings())
    with pytest.raises(HTTPException):
        oauth_service.begin(db_session, "google", "https://attacker.test/")
    with pytest.raises(HTTPException):
        oauth_service.begin(db_session, "github", "/")


def test_oauth_ticket_exchange_is_single_use_and_preserves_mfa(client, db_session):
    client.post(
        "/register",
        json={"username": "social-ticket", "email": "ticket@example.com", "password": "testpassword"},
    )
    ticket = token_record(db_session, "social-ticket", "oauth_session", 5 / 60)
    first = client.post("/account/oauth/exchange", json={"ticket": ticket})
    assert first.status_code == 200
    assert first.json()["access_token"]
    assert first.json()["new_account"] is False
    assert client.post("/account/oauth/exchange", json={"ticket": ticket}).status_code == 400

    user = db_session.query(User).filter_by(username="social-ticket").one()
    user.mfa_required = 1
    db_session.commit()
    mfa_ticket = token_record(db_session, "social-ticket", "oauth_session", 5 / 60)
    mfa = client.post("/account/oauth/exchange", json={"ticket": mfa_ticket}).json()
    assert mfa["mfa_required"] is True
    assert mfa["mfa_challenge"]


def test_oauth_callback_places_ticket_in_fragment(client, monkeypatch):
    monkeypatch.setattr(oauth_service, "complete", lambda *_args, **_kwargs: ("one-time-ticket", "/"))
    client.cookies.set("falcon_oauth_google", "state")
    response = client.get(
        "/account/oauth/google/callback?code=code&state=state",
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"].endswith("/#oauth_ticket=one-time-ticket")


def test_oauth_callback_rejects_other_browser(client, monkeypatch):
    monkeypatch.setattr(
        oauth_service, "complete", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("called"))
    )
    response = client.get("/account/oauth/google/callback?code=code&state=state", follow_redirects=False)
    assert response.status_code == 303
    assert "oauth_error=Sign-in+expired" in response.headers["location"]


def test_oauth_callback_sends_provider_errors_back_to_the_app(client):
    response = client.get("/account/oauth/google/callback?error=access_denied&state=s", follow_redirects=False)
    assert response.status_code == 303
    assert "#oauth_error=Sign-in+was+cancelled" in response.headers["location"]


def test_oauth_start_sets_browser_bound_cookie(client, monkeypatch):
    monkeypatch.setattr(oauth_service, "settings", _settings())
    response = client.get("/account/oauth/google/start")
    assert response.status_code == 200
    state = parse_qs(urlparse(response.json()["authorization_url"]).query)["state"][0]
    assert client.cookies.get("falcon_oauth_google") == state
    assert "httponly" in response.headers["set-cookie"].lower()


def test_github_oauth_uses_verified_email_endpoint(db_session, monkeypatch):
    configured = _settings()
    configured.github_oauth_client_id = "github-client"
    configured.github_oauth_client_secret = "github-secret"
    monkeypatch.setattr(oauth_service, "settings", configured)
    state = parse_qs(urlparse(oauth_service.begin(db_session, "github")).query)["state"][0]
    ticket, _ = oauth_service.complete(db_session, "github", "provider-code", state, session=_Github())
    assert ticket
    assert db_session.query(SocialIdentity).filter_by(provider="github", subject="12345").count() == 1


def test_social_login_never_claims_unverified_email_or_unverified_identity(client, db_session, monkeypatch):
    monkeypatch.setattr(oauth_service, "settings", _settings())
    client.post(
        "/register", json={"username": "existing-social", "email": "social@example.com", "password": "testpassword"}
    )
    db_session.query(User).filter_by(username="existing-social").update({"email_verified": 0})
    db_session.commit()
    for provider_session, status in ((_UnverifiedGoogle(), 403), (_Google(), 409)):
        state = parse_qs(urlparse(oauth_service.begin(db_session, "google")).query)["state"][0]
        with pytest.raises(HTTPException) as error:
            oauth_service.complete(db_session, "google", "provider-code", state, session=provider_session)
        assert error.value.status_code == status
    assert db_session.query(SocialIdentity).count() == 0


def test_authenticated_link_uses_bound_account_and_cannot_claim_another_identity(client, db_session, monkeypatch):
    monkeypatch.setattr(oauth_service, "settings", _settings())
    for username in ("link-owner", "other-owner"):
        client.post(
            "/register", json={"username": username, "email": f"{username}@example.com", "password": "testpassword"}
        )
    state = parse_qs(urlparse(oauth_service.begin(db_session, "google", link_username="link-owner")).query)["state"][0]
    ticket, _ = oauth_service.complete(db_session, "google", "code", state, session=_Google())
    assert ticket is None
    identity = db_session.query(SocialIdentity).one()
    assert identity.username == "link-owner"

    other_state = parse_qs(urlparse(oauth_service.begin(db_session, "google", link_username="other-owner")).query)[
        "state"
    ][0]
    with pytest.raises(HTTPException) as error:
        oauth_service.complete(db_session, "google", "code", other_state, session=_Google())
    assert error.value.status_code == 409
    assert db_session.query(SocialIdentity).one().username == "link-owner"


def test_link_start_requires_auth_and_unlink_requires_password(client, db_session, monkeypatch):
    monkeypatch.setattr(oauth_service, "settings", _settings())
    assert client.get("/account/oauth/google/link-start").status_code == 401
    client.post("/register", json={"username": "link-api", "email": "link-api@example.com", "password": "testpassword"})
    token = client.post("/login", data={"username": "link-api", "password": "testpassword"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    started = client.get("/account/oauth/google/link-start", headers=headers)
    assert started.status_code == 200
    state = parse_qs(urlparse(started.json()["authorization_url"]).query)["state"][0]
    assert db_session.query(OAuthLoginState).filter_by(link_username="link-api").one().used == 0
    oauth_service.complete(db_session, "google", "code", state, session=_Google())
    identity_id = client.get("/account/oauth/identities", headers=headers).json()[0]["id"]
    assert (
        client.post(
            f"/account/oauth/identities/{identity_id}/unlink", headers=headers, json={"current_password": "wrong"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/account/oauth/identities/{identity_id}/unlink",
            headers=headers,
            json={"current_password": "testpassword"},
        ).status_code
        == 200
    )
    assert client.get("/account/oauth/identities", headers=headers).json() == []


class _RejectingGithub:
    def __init__(self):
        self.sent = {}

    def post(self, _url, **kwargs):
        self.sent = kwargs["data"]
        return _Response({"error": "incorrect_client_credentials", "error_description": "The client_id and/or client_secret passed are incorrect."})


def test_oauth_trims_pasted_secrets_and_logs_the_provider_error(db_session, monkeypatch, caplog):
    settings = _settings()
    settings.github_oauth_client_id = " gh-client\n"
    settings.github_oauth_client_secret = "gh-secret \n"
    monkeypatch.setattr(oauth_service, "settings", settings)
    state = parse_qs(urlparse(oauth_service.begin(db_session, "github", "/")).query)["state"][0]
    session = _RejectingGithub()

    with caplog.at_level("WARNING"), pytest.raises(HTTPException) as error:
        oauth_service.complete(db_session, "github", "code", state, session=session)

    assert error.value.status_code == 502
    assert session.sent["client_id"] == "gh-client"
    assert session.sent["client_secret"] == "gh-secret"
    assert "incorrect_client_credentials" in caplog.text
    assert "gh-secret" not in caplog.text


def test_social_login_links_a_verified_account_with_the_same_verified_email(client, db_session, monkeypatch):
    monkeypatch.setattr(oauth_service, "settings", _settings())
    client.post(
        "/register", json={"username": "verified-owner", "email": "social@example.com", "password": "testpassword"}
    )
    db_session.query(User).filter_by(username="verified-owner").update({"email_verified": 1})
    db_session.commit()
    state = parse_qs(urlparse(oauth_service.begin(db_session, "google")).query)["state"][0]

    ticket, _ = oauth_service.complete(db_session, "google", "code", state, session=_Google())

    assert ticket
    assert db_session.query(SocialIdentity).one().username == "verified-owner"
    assert db_session.query(User).filter_by(email="social@example.com").count() == 1


def test_first_social_sign_in_is_reported_as_a_new_account_once(client, db_session, monkeypatch):
    monkeypatch.setattr(oauth_service, "settings", _settings())
    state = parse_qs(urlparse(oauth_service.begin(db_session, "google", "/")).query)["state"][0]
    ticket, _ = oauth_service.complete(db_session, "google", "provider-code", state, session=_Google())
    first = client.post("/account/oauth/exchange", json={"ticket": ticket})
    assert first.status_code == 200
    assert first.json()["access_token"]
    assert first.json()["new_account"] is True
    assert client.post("/account/oauth/exchange", json={"ticket": ticket}).status_code == 400

    # Signing in again with the same Google account is not a new sign-up.
    state = parse_qs(urlparse(oauth_service.begin(db_session, "google", "/")).query)["state"][0]
    again, _ = oauth_service.complete(db_session, "google", "provider-code", state, session=_Google())
    second = client.post("/account/oauth/exchange", json={"ticket": again})
    assert second.status_code == 200
    assert second.json()["new_account"] is False
