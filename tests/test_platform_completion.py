from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def auth():
    client.post(
        "/register", json={"username": "platformuser", "password": "testpassword", "email": "platform@example.com"}
    )
    r = client.post("/login", data={"username": "platformuser", "password": "testpassword"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_projects_and_tasks():
    from billing_support import grant_paid_code

    h = auth()
    grant_paid_code(client, h)
    p = client.post("/projects", headers=h, json={"name": "Falcon Build", "description": "Product"})
    assert p.status_code == 200
    pid = p.json()["id"]
    t = client.post(
        "/tasks",
        headers=h,
        json={"goal": "Prepare a product implementation plan", "project_id": pid, "approval_required": True},
    )
    assert t.status_code == 200
    tid = t.json()["id"]
    assert t.json()["status"] == "awaiting_approval"
    a = client.post(f"/tasks/{tid}/approve", headers=h)
    assert a.status_code == 200
    assert client.get("/tasks", headers=h).status_code == 200


def test_versioned_api():
    h = auth()
    assert client.get("/api/v1/projects", headers=h).status_code == 200


def test_mfa_setup():
    h = auth()
    r = client.post("/account/mfa/setup", headers=h)
    assert r.status_code == 200
    assert "secret" in r.json()


def test_api_key_auth():
    h = auth()
    r = client.post("/commercial/api-keys", headers=h, json={"name": "test"})
    assert r.status_code == 200
    key = r.json()["api_key"]
    assert client.get("/projects", headers={"Authorization": f"Bearer {key}"}).status_code == 200
