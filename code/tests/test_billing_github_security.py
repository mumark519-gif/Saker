def test_billing_checkout_fails_closed(auth_client):
    res = auth_client.post("/api/billing/checkout", json={"plan": "pro"})
    assert res.status_code == 503


def test_billing_portal_fails_closed(auth_client):
    res = auth_client.post("/api/billing/portal")
    assert res.status_code == 503


def test_github_connect_fails_without_oauth(auth_client):
    res = auth_client.get("/api/github/connect")
    assert res.status_code == 503


def test_csrf_required_on_mutating(auth_client):
    # Drop CSRF header
    auth_client.headers.pop("X-CSRF-Token", None)
    res = auth_client.post("/api/projects", json={"name": "X"})
    assert res.status_code == 403


def test_health_ready(client):
    assert client.get("/health").json()["status"] == "ok"
    ready = client.get("/ready")
    assert ready.status_code == 200
    body = ready.json()
    assert "database" in body
    assert "sandbox" in body
    assert "ai" in body
