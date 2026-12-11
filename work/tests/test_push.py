"""Push notifications: devices sign up, every new notification reaches them, gone devices are removed."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone

import pytest
from test_saker_care import _setup

from app.core.settings import settings
from app.database import SessionLocal
from app.models import Notification, PushSubscription
from app.services import push_service

SUB = {"endpoint": "https://push.example.com/send/abc123", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}, "device": "Android · Chrome"}


@pytest.fixture()
def vapid(monkeypatch):
    monkeypatch.setattr(push_service, "settings", replace(settings, vapid_public_key="BPublicKeyForTests",
                                                           vapid_private_key="private-key-for-tests"))
    sent: list[tuple[str, dict]] = []
    replies: dict[str, int | None] = {}

    def fake_send(sub, body):
        sent.append((sub.endpoint, json.loads(body)))
        return replies.get(sub.endpoint)

    monkeypatch.setattr(push_service, "_send_one", fake_send)
    # Send right away instead of on a background thread, so the test can see it.
    monkeypatch.setattr(push_service.threading, "Thread", lambda target, args, **_: type("T", (), {"start": lambda self: target(*args)})())
    return sent, replies


def test_push_is_off_until_the_server_has_keys(client):
    headers, _ = _setup(client)
    assert client.get("/notifications/push", headers=headers).json() == {"public_key": None, "devices": 0}
    # The app calls it under /api/v1, like every other route.
    assert client.get("/api/v1/notifications/push", headers=headers).json() == {"public_key": None, "devices": 0}
    assert client.post("/notifications/push", headers=headers, json=SUB).status_code == 503


def test_devices_get_every_new_notification_and_gone_ones_are_removed(client, vapid):
    sent, replies = vapid
    headers, _ = _setup(client)
    assert client.get("/notifications/push", headers=headers).json()["public_key"] == "BPublicKeyForTests"
    assert client.post("/notifications/push", headers=headers, json=SUB).status_code == 200
    assert client.post("/notifications/push", headers=headers, json=SUB).status_code == 200  # same device twice: one entry
    assert client.get("/notifications/push", headers=headers).json()["devices"] == 1

    assert client.post("/notifications/push/test", headers=headers).json() == {"sent": 1}
    assert sent[-1][1]["title"] == "Notifications are on"

    # Any notification Saker makes, from anywhere, reaches the phone after it's saved.
    with SessionLocal() as db:
        username = db.query(PushSubscription).one().username
        db.add(Notification(id="n" * 64, username=username, event_key="test:1", kind="work_done", work_job_id="job42",
                            mission_id=None, title="Your report is ready", message="Saker finished the report.",
                            created_at=datetime.now(timezone.utc)))
        db.commit()
    endpoint, body = sent[-1]
    assert endpoint == SUB["endpoint"] and body["title"] == "Your report is ready" and body["url"].endswith("/#/run/job42")

    # Nothing is sent for a notification that was never saved.
    count = len(sent)
    with SessionLocal() as db:
        db.add(Notification(id="r" * 64, username=username, event_key="test:2", kind="work_done", work_job_id=None,
                            mission_id=None, title="Rolled back", message="x", created_at=datetime.now(timezone.utc)))
        db.flush()
        db.rollback()
    assert len(sent) == count

    # The phone uninstalled the app: the push service says it's gone, and Saker forgets it.
    replies[SUB["endpoint"]] = 410
    client.post("/notifications/push/test", headers=headers)
    assert client.get("/notifications/push", headers=headers).json()["devices"] == 0


def test_a_device_can_be_turned_off_and_only_by_its_owner(client, vapid):
    headers, _ = _setup(client)
    other, _ = _setup(client)
    client.post("/notifications/push", headers=headers, json=SUB)
    client.post("/notifications/push/remove", headers=other, json={"endpoint": SUB["endpoint"]})
    assert client.get("/notifications/push", headers=headers).json()["devices"] == 1
    client.post("/notifications/push/remove", headers=headers, json={"endpoint": SUB["endpoint"]})
    assert client.get("/notifications/push", headers=headers).json()["devices"] == 0
    assert client.post("/notifications/push", headers=headers, json={**SUB, "endpoint": "http://insecure.example/x"}).status_code == 422
