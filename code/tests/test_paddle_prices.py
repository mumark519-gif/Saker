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
