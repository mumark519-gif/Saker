"""One Saker sign-in: people sign in on Saker Work and are handed to Saker Code."""

from urllib.parse import parse_qs, urlparse

from app.config import get_settings
from app.db import SessionLocal
from app.models import User
from app.services import handoff

SECRET = "shared-test-secret"


def _configure(monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", SECRET)
    monkeypatch.setattr(get_settings(), "saker_work_url", "https://work.example.test")


def test_link_from_work_creates_the_account_and_signs_in(client, monkeypatch):
    _configure(monkeypatch)
    token = handoff.issue(SECRET, audience="saker-code", email="New.Person@example.com", name="new-person")
    res = client.post("/api/auth/handoff", json={"token": token})
    assert res.status_code == 200, res.text
    assert res.json()["email"] == "new.person@example.com"
    assert res.headers.get("X-CSRF-Token")
    assert client.get("/api/auth/me").json()["email"] == "new.person@example.com"
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "new.person@example.com").one()
        assert user.email_verified is True


def test_link_works_only_once(client, monkeypatch):
    _configure(monkeypatch)
    token = handoff.issue(SECRET, audience="saker-code", email="once@example.com")
    assert client.post("/api/auth/handoff", json={"token": token}).status_code == 200
    assert client.post("/api/auth/handoff", json={"token": token}).status_code == 400


def test_forged_expired_or_misdirected_links_are_refused(client, monkeypatch):
    _configure(monkeypatch)
    for token in (
        handoff.issue("someone-elses-secret", audience="saker-code", email="x@example.com"),
        handoff.issue(SECRET, audience="saker-code", email="x@example.com", now=1),
        handoff.issue(SECRET, audience="saker-work", email="x@example.com"),
        "not-a-token",
    ):
        assert client.post("/api/auth/handoff", json={"token": token}).status_code == 400


def test_refused_when_shared_sign_in_is_not_configured(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", "")
    token = handoff.issue(SECRET, audience="saker-code", email="x@example.com")
    assert client.post("/api/auth/handoff", json={"token": token}).status_code == 400


def test_existing_account_is_reused(auth_client, monkeypatch):
    _configure(monkeypatch)
    me = auth_client.get("/api/auth/me").json()
    token = handoff.issue(SECRET, audience="saker-code", email=me["email"])
    res = auth_client.post("/api/auth/handoff", json={"token": token})
    assert res.status_code == 200 and res.json()["id"] == me["id"]


def test_link_to_work_for_the_signed_in_person(auth_client, monkeypatch):
    _configure(monkeypatch)
    email = auth_client.get("/api/auth/me").json()["email"]
    res = auth_client.post("/api/auth/handoff/work", json={})
    assert res.status_code == 200
    url = urlparse(res.json()["url"])
    assert url.netloc == "work.example.test"
    token = parse_qs(url.fragment.split("?", 1)[1])["token"][0]
    assert handoff.verify(SECRET, token, audience="saker-work")["email"] == email


def test_link_to_work_needs_configuration(auth_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_work_url", "")
    assert auth_client.post("/api/auth/handoff/work", json={}).status_code == 503


def test_first_name_from_work_replaces_a_username_but_not_a_chosen_name(client, monkeypatch):
    _configure(monkeypatch)
    first = handoff.issue(SECRET, audience="saker-code", email="umar@example.com", name="umarkt")
    assert client.post("/api/auth/handoff", json={"token": first}).status_code == 200
    again = handoff.issue(SECRET, audience="saker-code", email="umar@example.com", name="Muhammad")
    assert client.post("/api/auth/handoff", json={"token": again}).status_code == 200
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "umar@example.com").one()
        assert user.name == "Muhammad"
        user.name = "Muhammad Umar"
        db.commit()
    later = handoff.issue(SECRET, audience="saker-code", email="umar@example.com", name="Muhammad")
    assert client.post("/api/auth/handoff", json={"token": later}).status_code == 200
    with SessionLocal() as db:
        assert db.query(User).filter(User.email == "umar@example.com").one().name == "Muhammad Umar"
