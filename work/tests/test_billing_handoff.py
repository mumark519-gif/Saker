"""Work sends people to Saker Code for checkout and billing; it never takes payments."""
from types import SimpleNamespace

from auth_support import _auth

from app.api import billing


def test_checkout_and_portal_point_to_saker_code(client, monkeypatch):
    _, headers = _auth(client)
    monkeypatch.setattr(billing, "settings", SimpleNamespace(saker_code_public_url="https://code.saker.test/"))
    res = client.post("/billing/checkout?plan=pro", headers=headers)
    assert res.status_code == 200
    assert res.json()["checkout_url"] == "https://code.saker.test/app/settings/plans?plan=pro"
    assert client.post("/billing/portal", headers=headers).json()["portal_url"] == "https://code.saker.test/app/settings/plans"
    assert client.post("/billing/checkout?plan=free", headers=headers).status_code == 400


def test_checkout_explains_when_code_is_not_connected(client, monkeypatch):
    _, headers = _auth(client)
    monkeypatch.setattr(billing, "settings", SimpleNamespace(saker_code_public_url=None))
    res = client.post("/billing/checkout?plan=pro", headers=headers)
    assert res.status_code == 503 and "Saker Code" in res.json()["detail"]


def test_old_payment_webhook_is_gone(client):
    assert client.post("/billing/webhook", content=b"{}").status_code in {404, 405}


def test_choosing_a_plan_stays_in_saker_work(client, monkeypatch):
    """With shared billing on, Work asks Saker Code for the payment form and comes back to Work afterwards."""
    from app.enterprise.billing import shared

    _, headers = _auth(client)
    seen = {}

    def fake_post(path, body):
        seen.update(path=path, body=body)
        return {"checkout_url": "https://code.saker.test/checkout?_ptxn=txn_1&plan=pro", "switched": False}

    monkeypatch.setattr(shared, "enabled", lambda: True)
    monkeypatch.setattr(shared, "_email", lambda db, username: "me@example.com")
    monkeypatch.setattr(shared, "_post", fake_post)
    res = client.post("/billing/checkout?plan=business&interval=year", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["checkout_url"].startswith("https://code.saker.test/checkout?_ptxn=")
    assert seen["path"] == "/api/internal/billing/checkout"
    assert seen["body"]["plan"] == "team" and seen["body"]["interval"] == "year"
    assert seen["body"]["return_url"].endswith("/#/plan?paid=business")

    monkeypatch.setattr(shared, "_post", lambda path, body: {"ok": True, "switched": True})
    assert client.post("/billing/checkout?plan=max", headers=headers).json() == {"switched": True, "plan": "max"}


def test_extra_usage_is_bought_through_saker_code_and_comes_back(client, monkeypatch):
    from app.enterprise.billing import shared

    _, headers = _auth(client)
    seen = {}

    def fake_post(path, body):
        seen.update(path=path, body=body)
        return {"checkout_url": "https://code.saker.test/checkout?_ptxn=txn_9", "credits": 212500}

    monkeypatch.setattr(shared, "enabled", lambda: True)
    monkeypatch.setattr(shared, "_email", lambda db, username: "me@example.com")
    monkeypatch.setattr(shared, "_post", fake_post)
    assert client.post("/billing/extra-usage?usd=7", headers=headers).status_code == 400
    res = client.post("/billing/extra-usage?usd=25", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["checkout_url"].endswith("_ptxn=txn_9")
    assert seen["path"] == "/api/internal/billing/extra-usage" and seen["body"]["usd"] == 25
    assert seen["body"]["return_url"].endswith("/#/plan?extra=25")
