"""Texts and WhatsApp messages: confirm a number with a code, then Saker Care alerts and decisions reach the phone."""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from test_saker_care import _setup

from app.database import SessionLocal
from app.models import Notification, PhoneContact
from app.services import phone_messages, push_service


@pytest.fixture
def twilio(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(phone_messages, "settings", replace(
        phone_messages.settings, twilio_account_sid="AC123", twilio_auth_token="tok", twilio_whatsapp_from="+14155238886",
        twilio_sms_from="MG999", twilio_whatsapp_template_sid=None))

    def fake_post(url, data=None, auth=None, timeout=None):
        assert url.endswith("/Accounts/AC123/Messages.json") and auth == ("AC123", "tok")
        sent.append(dict(data))
        return SimpleNamespace(status_code=201)

    monkeypatch.setattr(phone_messages.requests, "post", fake_post)
    # Deliver right away instead of on a background thread.
    monkeypatch.setattr(push_service.threading, "Thread", lambda target, args, **_: type("T", (), {"start": lambda self: target(*args)})())
    return sent


def _note(username, kind, title="Your shop is down", key=None):
    with SessionLocal() as db:
        db.add(Notification(id=(key or kind).ljust(64, "x")[:64], username=username, event_key=key or kind, kind=kind,
                            work_job_id=None, mission_id=None, title=title, message="It stopped answering at 09:12.",
                            created_at=datetime.now(timezone.utc)))
        db.commit()


def test_off_until_the_server_has_twilio(client):
    headers, _ = _setup(client)
    assert client.get("/notifications/phone", headers=headers).json() == {"channels": [], "contact": None}
    assert client.get("/api/v1/notifications/phone", headers=headers).json() == {"channels": [], "contact": None}
    assert client.post("/notifications/phone", headers=headers, json={"phone": "+923001234567", "channel": "whatsapp"}).status_code == 503


def test_confirm_a_number_then_alerts_arrive_and_routine_ones_dont(client, twilio):
    headers, _ = _setup(client)
    assert client.get("/notifications/phone", headers=headers).json()["channels"] == ["whatsapp", "sms"]
    assert client.post("/notifications/phone", headers=headers, json={"phone": "0300 1234567", "channel": "whatsapp"}).status_code == 422
    started = client.post("/notifications/phone", headers=headers, json={"phone": "+92 300 123-4567", "channel": "whatsapp"})
    assert started.status_code == 200, started.text
    assert started.json()["contact"] == {"phone": "+923001234567", "channel": "whatsapp", "level": "important",
                                         "verified": False, "waiting_for_code": True}
    assert twilio[-1]["To"] == "whatsapp:+923001234567" and twilio[-1]["From"] == "whatsapp:+14155238886"
    code = re.search(r"\b(\d{6})\b", twilio[-1]["Body"]).group(1)

    with SessionLocal() as db:
        username = db.query(PhoneContact).filter(PhoneContact.phone == "+923001234567").one().username
    _note(username, "care_alert", key="before-verify")
    assert len(twilio) == 1  # nothing goes to a number that isn't confirmed yet

    assert client.post("/notifications/phone/verify", headers=headers, json={"code": "000000" if code != "000000" else "111111"}).status_code == 400
    assert client.post("/notifications/phone/verify", headers=headers, json={"code": code}).json()["contact"]["verified"] is True

    _note(username, "care_alert", key="alert-1")
    assert twilio[-1]["Body"].startswith("*Your shop is down*") and "/#/" in twilio[-1]["Body"]
    count = len(twilio)
    _note(username, "work_completed", title="Report ready", key="done-1")
    assert len(twilio) == count  # "important" doesn't send finished tasks
    client.patch("/notifications/phone", headers=headers, json={"level": "everything"})
    _note(username, "work_completed", title="Report ready", key="done-2")
    assert twilio[-1]["Body"].startswith("*Report ready*")

    # A busy day never floods the phone.
    with SessionLocal() as db:
        db.get(PhoneContact, username).sent_today = phone_messages.DAILY_LIMIT
        db.commit()
    count = len(twilio)
    _note(username, "care_alert", key="alert-2")
    assert len(twilio) == count

    assert client.delete("/notifications/phone", headers=headers).status_code == 204
    assert client.get("/notifications/phone", headers=headers).json()["contact"] is None


def test_sms_and_whatsapp_templates(client, twilio, monkeypatch):
    sent = twilio
    assert phone_messages._send("sms", "+15550001111", "Hi", "There")
    assert sent[-1] == {"To": "+15550001111", "MessagingServiceSid": "MG999", "Body": "Hi\nThere"}
    monkeypatch.setattr(phone_messages, "settings", replace(phone_messages.settings, twilio_whatsapp_template_sid="HX1"))
    assert phone_messages._send("whatsapp", "+15550001111", "Alert", "Body text")
    assert sent[-1]["ContentSid"] == "HX1" and '"1": "Alert"' in sent[-1]["ContentVariables"] and "Body" not in sent[-1]


def test_codes_expire_after_too_many_tries(client, twilio):
    headers, _ = _setup(client)
    client.post("/notifications/phone", headers=headers, json={"phone": "+15550002222", "channel": "sms"})
    for _ in range(phone_messages.MAX_ATTEMPTS):
        client.post("/notifications/phone/verify", headers=headers, json={"code": "999999x"})
    assert client.post("/notifications/phone/verify", headers=headers, json={"code": "123456"}).status_code == 410
