def test_public_plans_catalog(client):
    res = client.get("/api/billing/plans")
    assert res.status_code == 200
    body = res.json()
    codes = {p["code"] for p in body["plans"]}
    assert {"free", "pro", "max", "team", "enterprise"} <= codes
    for plan in body["plans"]:
        assert "price_month_cents" in plan
        assert "highlights" in plan


def test_register_creates_credit_wallet(client):
    email = "credits-user@example.com"
    res = client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "C"})
    assert res.status_code == 200, res.text
    credits = client.get("/api/billing/credits")
    assert credits.status_code == 200
    body = credits.json()
    assert body["balance"] > 0
    assert body["plan"] == "free"
    tx = client.get("/api/billing/credits/transactions")
    assert tx.status_code == 200
    assert len(tx.json()["transactions"]) >= 1
