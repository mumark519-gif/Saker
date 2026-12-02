from app import main as app_main


def test_sign_in_is_rate_limited(client, monkeypatch):
    # Patch the settings object the middleware reads.
    monkeypatch.setattr(app_main.settings, "rate_limit_auth_per_minute", 3)
    body = {"email": "nobody@example.com", "password": "wrong-password-123"}
    codes = [client.post("/api/auth/login", json=body).status_code for _ in range(5)]
    assert 429 not in codes[:3]
    assert codes[3:] == [429, 429]
