"""Saker Code's agents reach the person's phone through Saker Work (push, and WhatsApp or texts when on)."""
from __future__ import annotations

import dataclasses

import pytest
from test_push import SUB

from app.api import internal_memory, internal_notify
from app.database import SessionLocal
from app.models import Notification, User
from app.services import push_service

TOKEN = "x" * 40


@pytest.fixture
def linked(monkeypatch):
    s = dataclasses.replace(internal_notify.settings, saker_internal_token=TOKEN, saker_code_public_url="https://code.example")
    monkeypatch.setattr(internal_memory, "settings", s)
    monkeypatch.setattr(internal_notify, "settings", s)


def _person(client):
    from auth_support import _auth

    username, headers = _auth(client)
    with SessionLocal() as db:
        user = db.query(User).filter(User.username == username).one()
        user.email_verified = True
        db.commit()
        return headers, user.email, user.username


def test_code_events_become_notifications_that_open_saker_code(client, linked, monkeypatch):
    headers, email, username = _person(client)
    body = {"email": email, "key": "code:t1:code_needs_you:rm", "kind": "code_needs_you", "title": "Saker Code needs your OK",
            "message": "Clean up wants to run: rm -rf build", "path": "/app/agents/p1"}
    assert client.post("/api/internal/notify", json=body).status_code == 401
    assert client.post("/api/internal/notify", json=body, headers={"X-Saker-Internal-Token": "nope"}).status_code == 401
    assert client.post("/api/internal/notify", json={**body, "email": "nobody@example.com"},
                       headers={"X-Saker-Internal-Token": TOKEN}).status_code == 404

    # The push goes to the phone and opens Saker Code, not Saker Work.
    sent = []
    monkeypatch.setattr(push_service, "settings", dataclasses.replace(push_service.settings, vapid_public_key="B", vapid_private_key="k"))
    monkeypatch.setattr(push_service, "_send_one", lambda sub, payload: sent.append(payload))
    monkeypatch.setattr(push_service.threading, "Thread", lambda target, args, **_: type("T", (), {"start": lambda self: target(*args)})())
    assert client.post("/notifications/push", headers=headers, json=SUB).status_code == 200

    ok = client.post("/api/internal/notify", json=body, headers={"X-Saker-Internal-Token": TOKEN})
    assert ok.json() == {"ok": True}
    assert '"url": "https://code.example/app/agents/p1"' in sent[-1] and "Saker Code needs your OK" in sent[-1]
    again = client.post("/api/internal/notify", json=body, headers={"X-Saker-Internal-Token": TOKEN})
    assert again.json()["duplicate"] is True and len(sent) == 1
    with SessionLocal() as db:
        assert db.query(Notification).filter(Notification.username == username, Notification.kind == "code_needs_you").count() == 1
    assert client.post("/api/internal/notify", json={**body, "path": "https://evil.example"},
                       headers={"X-Saker-Internal-Token": TOKEN}).status_code == 422
