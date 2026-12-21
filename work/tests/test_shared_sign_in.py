"""One Saker sign-in: Saker Work hands people to Saker Code and accepts them back."""

import dataclasses
from urllib.parse import parse_qs, urlparse

from app.api import auth_security
from app.models import User
from app.services import handoff

SECRET = "shared-test-secret"


def _register_and_login(client, username="handoff-user"):
    password = "handoff-password-123"
    assert client.post(
        "/register", json={"username": username, "email": f"{username}@example.test", "password": password},
    ).status_code == 200
    login = client.post("/login", data={"username": username, "password": password})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _configure(monkeypatch):
    configured = dataclasses.replace(
        auth_security.settings, saker_internal_token=SECRET, saker_code_public_url="https://code.example.test",
    )
    monkeypatch.setattr(auth_security, "settings", configured)


def _verify_email(db_session, username):
    user = db_session.query(User).filter(User.username == username).first()
    user.email_verified = 1
    db_session.commit()


def test_handoff_to_code_needs_a_verified_email(client, monkeypatch, db_session):
    _configure(monkeypatch)
    headers = _register_and_login(client)
    assert client.post("/account/handoff/code", headers=headers, json={}).status_code == 403

    _verify_email(db_session, "handoff-user")
    res = client.post("/account/handoff/code", headers=headers, json={"next": "/app/projects"})
    assert res.status_code == 200
    url = urlparse(res.json()["url"])
    assert url.netloc == "code.example.test" and url.path == "/auth/continue"
    fragment = parse_qs(url.fragment)
    assert fragment["next"] == ["/app/projects"]
    claims = handoff.verify(SECRET, fragment["token"][0], audience="saker-code")
    assert claims["email"] == "handoff-user@example.test"


def test_handoff_to_code_never_points_at_another_host(client, monkeypatch, db_session):
    _configure(monkeypatch)
    headers = _register_and_login(client)
    _verify_email(db_session, "handoff-user")
    res = client.post("/account/handoff/code", headers=headers, json={"next": "//evil.example/steal"})
    assert parse_qs(urlparse(res.json()["url"]).fragment)["next"] == ["/app"]


def test_link_from_code_signs_in_once(client, monkeypatch, db_session):
    _configure(monkeypatch)
    _register_and_login(client)
    _verify_email(db_session, "handoff-user")
    token = handoff.issue(SECRET, audience="saker-work", email="Handoff-User@example.test")

    first = client.post("/account/handoff/exchange", json={"token": token})
    assert first.status_code == 200 and first.json()["access_token"]
    me = client.get("/account/me", headers={"Authorization": f"Bearer {first.json()['access_token']}"})
    assert me.json()["username"] == "handoff-user"

    again = client.post("/account/handoff/exchange", json={"token": token})
    assert again.status_code == 400


def test_link_meant_for_code_or_forged_is_refused(client, monkeypatch, db_session):
    _configure(monkeypatch)
    _register_and_login(client)
    _verify_email(db_session, "handoff-user")
    wrong_audience = handoff.issue(SECRET, audience="saker-code", email="handoff-user@example.test")
    forged = handoff.issue("someone-elses-secret", audience="saker-work", email="handoff-user@example.test")
    expired = handoff.issue(SECRET, audience="saker-work", email="handoff-user@example.test", now=1)
    for token in (wrong_audience, forged, expired):
        assert client.post("/account/handoff/exchange", json={"token": token}).status_code == 400


def test_link_from_code_for_unknown_or_unverified_email_is_refused(client, monkeypatch):
    _configure(monkeypatch)
    _register_and_login(client)  # email not verified
    token = handoff.issue(SECRET, audience="saker-work", email="handoff-user@example.test")
    assert client.post("/account/handoff/exchange", json={"token": token}).status_code == 404
    nobody = handoff.issue(SECRET, audience="saker-work", email="nobody@example.test")
    assert client.post("/account/handoff/exchange", json={"token": nobody}).status_code == 404


def test_sign_in_and_password_reset_accept_email(client):
    _register_and_login(client, "email-user")
    login = client.post("/login", data={"username": "Email-User@example.test", "password": "handoff-password-123"})
    assert login.status_code == 200 and login.json()["access_token"]
    reset = client.post("/account/request-password-reset", params={"username": "email-user@example.test"})
    assert reset.status_code == 200


def test_desktop_sign_in_from_the_browser_signs_the_app_in_once(client, monkeypatch, db_session):
    _configure(monkeypatch)
    headers = _register_and_login(client, "desktop-user")
    # A confirmed email first, like Claude's account confirmation.
    assert client.post("/account/handoff/desktop", headers=headers).status_code == 403
    _verify_email(db_session, "desktop-user")
    res = client.post("/account/handoff/desktop", headers=headers)
    assert res.status_code == 200
    token = res.json()["token"]
    assert handoff.verify(SECRET, token, audience="saker-work")["email"] == "desktop-user@example.test"
    # The app trades it for its own session, once.
    first = client.post("/account/handoff/exchange", json={"token": token})
    assert first.status_code == 200 and first.json()["access_token"]
    assert client.post("/account/handoff/exchange", json={"token": token}).status_code == 400


def test_desktop_sign_in_needs_a_signed_in_browser(client, monkeypatch):
    _configure(monkeypatch)
    assert client.post("/account/handoff/desktop").status_code == 401
