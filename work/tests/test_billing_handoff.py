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
