from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _auth():
    username = "automation_user"
    client.post("/register", json={"username": username, "password": "testpassword", "email": "automation@example.com"})
    response = client.post("/login", data={"username": username, "password": "testpassword"})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_automation_crud():
    from billing_support import grant_paid_code

    headers = _auth()
    grant_paid_code(client, headers)
    created = client.post("/automations", headers=headers, json={
        "name": "Daily brief",
        "instruction": "Prepare the daily brief",
        "schedule": "0 9 * * *",
    })
    assert created.status_code == 200
    automation_id = created.json()["id"]

    listed = client.get("/automations", headers=headers)
    assert listed.status_code == 200
    assert any(item["id"] == automation_id for item in listed.json()["automations"])

    updated = client.patch(f"/automations/{automation_id}", headers=headers, json={"enabled": False})
    assert updated.status_code == 200
    assert updated.json()["enabled"] is False

    deleted = client.delete(f"/automations/{automation_id}", headers=headers)
    assert deleted.status_code == 200
