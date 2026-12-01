def test_register_login_me_logout(client):
    reg = client.post(
        "/api/auth/register",
        json={"email": "a@example.com", "password": "password123", "name": "A"},
    )
    assert reg.status_code == 200
    assert reg.json()["email"] == "a@example.com"
    csrf = reg.headers["X-CSRF-Token"]

    me = client.get("/api/auth/me")
    assert me.status_code == 200

    out = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}, json={})
    assert out.status_code == 200

    me2 = client.get("/api/auth/me")
    assert me2.status_code == 401

    login = client.post("/api/auth/login", json={"email": "a@example.com", "password": "password123"})
    assert login.status_code == 200
    assert login.headers.get("X-CSRF-Token")


def test_password_not_returned(auth_client):
    me = auth_client.get("/api/auth/me")
    assert "password" not in me.json()
    assert "password_hash" not in me.json()
