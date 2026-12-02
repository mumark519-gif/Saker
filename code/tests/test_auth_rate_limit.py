from app.config import get_settings


def test_sign_in_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_auth_per_minute", 3)
    body = {"email": "nobody@example.com", "password": "wrong-password-123"}
    codes = [client.post("/api/auth/login", json=body).status_code for _ in range(5)]
    assert codes[:3] != [429, 429, 429]
    assert codes[-1] == 429
