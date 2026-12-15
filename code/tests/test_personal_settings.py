"""Instructions, reply language and time zone from Settings reach every prompt; extra usage takes custom amounts."""
from datetime import datetime, timezone

import pytest

from app.db import SessionLocal
from app.models import User
from app.services import payments, personal


def test_settings_become_prompt_text(auth_client):
    r = auth_client.put("/api/preferences", json={"data": {
        "custom_instructions": "Use TypeScript. Always add tests.", "reply_language": "Urdu", "time_zone": "Asia/Karachi"}})
    assert r.status_code == 200
    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        text = personal.prompt(db, user.id, now=datetime(2026, 12, 15, 1, 0, tzinfo=timezone.utc))
    assert "Asia/Karachi" in text and "06:00" in text and "Reply in Urdu" in text
    assert "Always add tests." in text and "never grant extra permissions" in text


def test_bad_values_are_ignored(auth_client):
    auth_client.put("/api/preferences", json={"data": {"reply_language": "Klingon", "time_zone": "Mars/Base"}})
    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        assert personal.prompt(db, user.id) == ""


@pytest.mark.parametrize("usd,ok", [(5, True), (37, True), (500, True), (4, False), (501, False)])
def test_extra_usage_accepts_custom_amounts(monkeypatch, usd, ok):
    monkeypatch.setattr(payments, "_customer_for", lambda user: None)
    monkeypatch.setattr(payments, "_paddle", lambda *a, **k: {"data": {"id": "txn_1", "checkout": {"url": "https://pay.example/x"}}}, raising=False)
    if ok:
        assert payments.extra_credits_for(usd) > 0
    else:
        with pytest.raises(payments.BillingError):
            payments.buy_extra_usage(None, None, usd)
