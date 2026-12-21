def test_public_plans_catalog(client):
    res = client.get("/api/billing/plans")
    assert res.status_code == 200
    body = res.json()
    codes = {p["code"] for p in body["plans"]}
    assert codes == {"free", "pro", "max", "ultra", "team", "enterprise"}  # Key is no longer sold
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
    assert body["plan"] == "free" and body["balance"] == 0
    assert body["session"]["limit"] == 1_000 and body["weekly"]["used"] == 0 and body["blocked"] is None
    tx = client.get("/api/billing/credits/transactions")
    assert tx.status_code == 200
