"""A plan without a PADDLE_PRICE_* setting (Ultra) still sells: Saker finds its price in Paddle or creates it once."""
from app.config import get_settings
from app.services import payments


class FakePaddle:
    def __init__(self, prices=None):
        self.prices = list(prices or [])
        self.calls = []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path.split("?")[0]))
        if method == "GET" and path.startswith("/prices"):
            return self.prices
        if method == "POST" and path == "/products":
            return {"id": "pro_ultra", **body}
        if method == "POST" and path == "/prices":
            price = {"id": f"pri_{body['billing_cycle']['interval']}", **body}
            self.prices.append(price)
            return price
        raise AssertionError(path)


def _setup(monkeypatch, fake):
    settings = get_settings()
    monkeypatch.setattr(settings, "billing_provider", "paddle")
    monkeypatch.setattr(settings, "paddle_api_key", "pdl_test")
    monkeypatch.setattr(settings, "paddle_price_ultra", "")
    monkeypatch.setattr(settings, "paddle_price_ultra_yearly", "")
    monkeypatch.setattr(payments, "_request", fake)
    payments._found.clear()
    payments._products.clear()
    payments._checked_at = 0.0


def test_ultra_is_created_once_at_the_right_price(monkeypatch):
    fake = FakePaddle()
    _setup(monkeypatch, fake)
    assert payments.ensure_price("ultra", "month") == "pri_month"
    created = [p for p in fake.prices if p["custom_data"]["saker_plan"] == "ultra"]
    assert {p["unit_price"]["amount"] for p in created} == {"20000", "200000"}
    assert all(p["unit_price"]["currency_code"] == "USD" for p in created)
    assert payments.ensure_price("ultra", "year") == "pri_year"
    assert sum(1 for c in fake.calls if c == ("POST", "/products")) == 1  # never twice
    assert payments.plan_for_price("pri_year") == "ultra"  # webhooks know whose plan it is
    payments._found.clear()


def test_an_existing_ultra_price_in_paddle_is_used(monkeypatch):
    existing = {"id": "pri_existing", "product_id": "pro_old", "billing_cycle": {"interval": "month", "frequency": 1},
                "unit_price": {"amount": "20000", "currency_code": "USD"}, "product": {"name": "Saker Ultra"}, "custom_data": None}
    fake = FakePaddle([existing])
    _setup(monkeypatch, fake)
    assert payments.ensure_price("ultra", "month") == "pri_existing"
    assert all(c[0] == "GET" for c in fake.calls)  # nothing made
    assert payments.ensure_price("ultra", "year") == "pri_year"
    made = [p for p in fake.prices if p["id"] == "pri_year"][0]
    assert made["product_id"] == "pro_old" and ("POST", "/products") not in fake.calls  # joins the existing product
    payments._found.clear()


def test_configured_prices_win_and_nothing_is_created(monkeypatch):
    fake = FakePaddle()
    _setup(monkeypatch, fake)
    monkeypatch.setattr(get_settings(), "paddle_price_ultra", "pri_from_env")
    assert payments.ensure_price("ultra", "month") == "pri_from_env" and fake.calls == []
    payments._found.clear()


def test_when_paddle_wont_let_saker_make_products_ultra_goes_inline(monkeypatch):
    from app.services.payments import BillingError

    calls = []

    def refusing(method, path, body=None):
        calls.append((method, path.split("?")[0], body))
        if method == "GET":
            return []
        raise BillingError("The payment provider didn't accept that.")  # 403: not authorized to create product

    _setup(monkeypatch, refusing)
    payments._cannot_create = False
    item = payments._line_item("ultra", "month")
    assert item["price"]["unit_price"] == {"amount": "20000", "currency_code": "USD"}
    assert item["price"]["billing_cycle"] == {"interval": "month", "frequency": 1}
    assert item["price"]["product"]["name"] == "Saker Ultra"
    before = len(calls)
    payments._line_item("ultra", "year")
    assert len(calls) == before  # doesn't keep asking Paddle once it said no
    payments._cannot_create = False


def test_extra_usage_is_bought_and_granted_once(monkeypatch):
    import json
    import time
    import hmac
    import hashlib
    from fastapi.testclient import TestClient

    from app.db import SessionLocal
    from app.main import app
    from app.models import User
    from app.services import credits as credit_service

    settings = get_settings()
    monkeypatch.setattr(settings, "billing_provider", "paddle")
    monkeypatch.setattr(settings, "paddle_api_key", "pdl_test")
    monkeypatch.setattr(settings, "paddle_webhook_secret", "whsec")
    sent = []

    def fake(method, path, body=None):
        sent.append((method, path, body))
        if path.startswith("/customers"):
            return []
        return {"id": "txn_extra", "checkout": {"url": "https://saker.example/checkout?_ptxn=txn_extra"}}

    monkeypatch.setattr(payments, "_request", fake)
    with SessionLocal() as db:
        user = User(email="extra@example.com", password_hash="x", name="E", email_verified=True)
        db.add(user)
        db.commit()
        out = payments.buy_extra_usage(db, user, 25)
        user_id = user.id
    assert out["credits"] == payments.extra_credits_for(25) == 212_500  # $25 buys $21.25 of model use
    body = sent[-1][2]
    assert body["items"][0]["price"]["unit_price"]["amount"] == "2500" and "billing_cycle" not in body["items"][0]["price"]
    event = {"event_id": "evt_extra", "event_type": "transaction.completed",
             "data": {"id": "txn_extra", "status": "completed", "custom_data": body["custom_data"],
                      "details": {"totals": {"grand_total": "2500"}}, "currency_code": "USD"}}
    raw = json.dumps(event).encode()
    ts = str(int(time.time()))
    sig = hmac.new(b"whsec", f"{ts}:".encode() + raw, hashlib.sha256).hexdigest()
    client = TestClient(app)
    for _ in range(2):  # Paddle may send it twice
        r = client.post("/api/billing/webhook", content=raw, headers={"Paddle-Signature": f"ts={ts};h1={sig}"})
        assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert credit_service.wallet_summary(db, db.get(User, user_id))["extra_credits"] == 212_500
    try:
        payments.buy_extra_usage(None, None, 7)  # type: ignore[arg-type]
    except payments.BillingError:
        pass
    else:
        raise AssertionError("odd amounts are refused")
