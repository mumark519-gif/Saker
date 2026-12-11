"""Paddle billing: signature checks, webhooks change plans, checkout, cancel, portal."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid

import pytest

import app.db as db_mod
from app.config import get_settings
from app.models import BillingEvent, PlanTier, Subscription, User
from app.services import payments

SECRET = "pdl_ntfset_test"


@pytest.fixture()
def paddle(monkeypatch):
    s = get_settings()
    values = {
        "billing_provider": "paddle",
        "paddle_api_key": "pdl_test_key",
        "paddle_webhook_secret": SECRET,
        "paddle_client_token": "test_client_token",
        "paddle_environment": "sandbox",
        "paddle_price_pro": "pri_pro_m",
        "paddle_price_pro_yearly": "pri_pro_y",
        "paddle_price_max": "pri_max_m",
        "paddle_price_key": "pri_key_m",
    }
    for k, v in values.items():
        monkeypatch.setattr(s, k, v)
    calls: list[tuple[str, str, dict | None]] = []

    def fake_request(method, path, body=None):
        calls.append((method, path, body))
        if path == "/transactions":
            return {"id": "txn_1", "checkout": {"url": "https://saker.example/checkout?_ptxn=txn_1"}}
        if path.endswith("/portal-sessions"):
            return {"urls": {"general": {"overview": "https://customer-portal.paddle.com/x"}}}
        if method == "POST" and path == "/products":
            return {"id": "pro_new"}
        if method == "POST" and path == "/prices":
            return {"id": f"pri_new_{body['billing_cycle']['interval']}"}
        if method == "GET" and path.startswith("/prices"):
            return []
        return {}

    monkeypatch.setattr(payments, "_request", fake_request)
    return calls


def _sign(body: bytes, ts: int | None = None, secret: str = SECRET) -> str:
    ts = ts or int(time.time())
    h1 = hmac.new(secret.encode(), f"{ts}:".encode() + body, hashlib.sha256).hexdigest()
    return f"ts={ts};h1={h1}"


def _user() -> User:
    with db_mod.SessionLocal() as db:
        return db.query(User).first()


def _send(client, event: dict, signature: str | None = None):
    body = json.dumps(event).encode()
    return client.post(
        "/api/billing/webhook",
        content=body,
        headers={"Paddle-Signature": signature or _sign(body), "content-type": "application/json"},
    )


def _sub_event(user_id, *, etype="subscription.activated", status="active", price="pri_pro_m", event_id=None, scheduled=None):
    return {
        "event_id": event_id or f"evt_{uuid.uuid4().hex[:10]}",
        "event_type": etype,
        "data": {
            "id": "sub_1",
            "status": status,
            "customer_id": "ctm_1",
            "custom_data": {"user_id": str(user_id), "plan": "pro"},
            "items": [{"price": {"id": price}, "quantity": 1}],
            "current_billing_period": {"ends_at": "2027-01-04T00:00:00Z"},
            "scheduled_change": {"action": scheduled} if scheduled else None,
        },
    }


def test_signature_rules():
    body = b'{"a":1}'
    payments.verify_signature(body, _sign(body), SECRET)
    with pytest.raises(payments.BillingError):
        payments.verify_signature(body, _sign(body, secret="other"), SECRET)
    with pytest.raises(payments.BillingError):
        payments.verify_signature(body, _sign(body, ts=int(time.time()) - 3600), SECRET)
    with pytest.raises(payments.BillingError):
        payments.verify_signature(body + b" ", _sign(body), SECRET)
    with pytest.raises(payments.BillingError):
        payments.verify_signature(body, None, SECRET)


def test_checkout_returns_paddle_url(auth_client, paddle):
    res = auth_client.post("/api/billing/checkout", json={"plan": "pro", "interval": "year"})
    assert res.status_code == 200, res.text
    assert "_ptxn=txn_1" in res.json()["checkout_url"]
    method, path, body = paddle[-1]
    assert (method, path) == ("POST", "/transactions")
    assert body["items"] == [{"price_id": "pri_pro_y", "quantity": 1}]
    assert body["custom_data"]["plan"] == "pro"
    # A plan with no price set gets one made in Paddle (once), so it still sells.
    payments._found.clear(); payments._products.clear(); payments._checked_at = 0.0
    team = auth_client.post("/api/billing/checkout", json={"plan": "team"})
    assert team.status_code == 200 and paddle[-1][2]["items"] == [{"price_id": "pri_new_month", "quantity": 1}]
    assert any(c[:2] == ("POST", "/products") for c in paddle)
    payments._found.clear(); payments._products.clear()
    assert auth_client.get("/api/billing/paddle-config").json() == {"environment": "sandbox", "client_token": "test_client_token"}


def test_webhook_upgrades_changes_and_cancels(auth_client, paddle):
    user = _user()
    assert _send(auth_client, _sub_event(user.id)).status_code == 200
    with db_mod.SessionLocal() as db:
        u = db.get(User, user.id)
        sub = db.query(Subscription).filter(Subscription.user_id == user.id).one()
        assert u.plan == PlanTier.pro and sub.provider == "paddle" and sub.provider_customer_id == "ctm_1"
        assert sub.current_period_end is not None

    # Plan change to Max arrives as subscription.updated with the new price.
    _send(auth_client, _sub_event(user.id, etype="subscription.updated", price="pri_max_m"))
    with db_mod.SessionLocal() as db:
        assert db.get(User, user.id).plan == PlanTier.max

    # Cancel at period end keeps access; the final canceled event moves to Free.
    assert auth_client.post("/api/billing/subscription/cancel").json()["status"] == "cancelling"
    assert paddle[-1][1] == "/subscriptions/sub_1/cancel"
    _send(auth_client, _sub_event(user.id, etype="subscription.updated", price="pri_max_m", scheduled="cancel"))
    with db_mod.SessionLocal() as db:
        assert db.get(User, user.id).plan == PlanTier.max
    _send(auth_client, _sub_event(user.id, etype="subscription.canceled", status="canceled", price="pri_max_m"))
    with db_mod.SessionLocal() as db:
        assert db.get(User, user.id).plan == PlanTier.free


def test_webhook_rejects_bad_signature_and_ignores_duplicates(auth_client, paddle):
    user = _user()
    event = _sub_event(user.id, event_id="evt_dup")
    assert _send(auth_client, event, signature="ts=1;h1=bad").status_code == 400
    with db_mod.SessionLocal() as db:
        assert db.get(User, user.id).plan == PlanTier.free
    assert _send(auth_client, event).json()["applied"] is True
    assert _send(auth_client, event).json().get("duplicate") is True
    with db_mod.SessionLocal() as db:
        assert db.query(BillingEvent).filter(BillingEvent.provider_ref == "evt_dup").count() == 1


def test_past_due_keeps_plan_and_portal_opens(auth_client, paddle):
    user = _user()
    _send(auth_client, _sub_event(user.id))
    _send(auth_client, _sub_event(user.id, etype="subscription.past_due", status="past_due"))
    with db_mod.SessionLocal() as db:
        assert db.get(User, user.id).plan == PlanTier.pro
        assert db.query(Subscription).filter(Subscription.user_id == user.id).one().status == "past_due"
    assert auth_client.post("/api/billing/portal").json()["url"].startswith("https://customer-portal.paddle.com")


def test_checkout_off_without_paddle(auth_client):
    assert auth_client.post("/api/billing/checkout", json={"plan": "pro"}).status_code == 503


def test_checkout_knows_the_customer_so_paddle_skips_the_email_step(auth_client, paddle):
    auth_client.post("/api/billing/checkout", json={"plan": "pro"})
    paths = [p for _, p, _ in paddle]
    assert paths[0].startswith("/customers?email=") and paths[1] == "/customers"  # not found, so created
    assert paddle[-1][1] == "/transactions"


def test_full_lifecycle_preview_resume_receipts_and_failed_payment(auth_client, paddle, monkeypatch):
    user = _user()
    _send(auth_client, _sub_event(user.id))  # subscribed to Pro

    original = payments._request

    def fake(method, path, body=None):
        paddle.append((method, path, body))
        if path.endswith("/preview"):
            return {"currency_code": "USD", "immediate_transaction": {"details": {"totals": {"grand_total": "6700"}}},
                    "recurring_transaction_details": {"totals": {"grand_total": "10000"}}, "next_billed_at": "2027-01-04T00:00:00Z"}
        if path == "/subscriptions/sub_1":
            return {"status": "active", "items": [{"price": {"billing_cycle": {"interval": "month"}}}],
                    "next_billed_at": "2027-01-04T00:00:00Z", "currency_code": "USD",
                    "next_transaction": {"details": {"totals": {"grand_total": "2000"}}},
                    "management_urls": {"update_payment_method": "https://pay.paddle.io/update"}}
        if path.endswith("/invoice"):
            return {"url": "https://paddle.example/invoice.pdf"}
        return original(method, path, body)

    monkeypatch.setattr(payments, "_request", fake)
    preview = auth_client.post("/api/billing/subscription/change/preview", json={"plan": "max"}).json()
    assert preview["due_today"] == 6700 and preview["renews_at"] == 10000

    # Ultra can be switched to from Settings; the retired Key plan can't.
    assert auth_client.post("/api/billing/subscription/change/preview", json={"plan": "ultra"}).status_code == 200
    assert auth_client.post("/api/billing/subscription/change", json={"plan": "ultra", "interval": "year"}).json()["plan"] == "ultra"
    assert auth_client.post("/api/billing/subscription/change", json={"plan": "key"}).status_code == 422
    with pytest.raises(payments.BillingError):
        payments.change_plan(None, user, "key")

    live = auth_client.get("/api/billing/subscription").json()["paddle"]
    assert live["interval"] == "month" and live["next_amount"] == 2000 and live["update_payment_url"]

    # Someone with a plan can't start a second checkout.
    assert auth_client.post("/api/billing/checkout", json={"plan": "max"}).status_code == 400

    auth_client.post("/api/billing/subscription/cancel")
    assert auth_client.post("/api/billing/subscription/resume").json()["status"] == "active"
    assert paddle[-1] == ("PATCH", "/subscriptions/sub_1", {"scheduled_change": None})

    # A completed payment shows as a readable entry with a receipt; noise events are hidden.
    _send(auth_client, {"event_id": "evt_pay", "event_type": "transaction.completed",
                        "data": {"id": "txn_9", "subscription_id": "sub_1", "customer_id": "ctm_1", "currency_code": "USD",
                                 "custom_data": {"user_id": str(user.id), "plan": "pro"}, "details": {"totals": {"grand_total": "2000"}}}})
    _send(auth_client, {"event_id": "evt_noise", "event_type": "transaction.created",
                        "data": {"id": "txn_9", "custom_data": {"user_id": str(user.id)}}})
    events = auth_client.get("/api/billing/history").json()["events"]
    payment = next(e for e in events if e["kind"] == "transaction.completed")
    assert payment["label"] == "Payment for Pro" and payment["receipt"] and payment["transaction_id"] == "txn_9"
    assert all(e["kind"] != "transaction.created" for e in events)
    assert auth_client.get("/api/billing/receipts/txn_9").json()["url"].endswith(".pdf")
    assert auth_client.get("/api/billing/receipts/txn_someone_else").status_code == 400

    _send(auth_client, {"event_id": "evt_fail", "event_type": "transaction.payment_failed",
                        "data": {"id": "txn_10", "subscription_id": "sub_1", "custom_data": {"user_id": str(user.id)}}})
    assert auth_client.get("/api/billing/subscription").json()["status"] == "past_due"
