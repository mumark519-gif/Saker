"""Shared account helper for API tests."""
from uuid import uuid4


def _auth(client):
    suffix = uuid4().hex[:8]
    username = f"falcon-test-{suffix}"
    password = "testpassword"
    response = client.post(
        "/register",
        json={"username": username, "password": password, "email": f"{suffix}@example.com"},
    )
    assert response.status_code in {200, 201}
    login = client.post("/login", data={"username": username, "password": password})
    assert login.status_code == 200
    return username, {"Authorization": f"Bearer {login.json()['access_token']}"}
