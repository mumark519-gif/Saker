"""The desktop app signs in with a bearer token, because its webview can't use the API's cookies."""
import uuid

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


def _register(client, desktop: bool):
    headers = {"X-Saker-Client": "desktop"} if desktop else {}
    return client.post("/api/auth/register", headers=headers, json={
        "email": f"d-{uuid.uuid4().hex[:8]}@example.com", "password": "password123", "name": "D"})


def test_desktop_gets_a_token_and_uses_it_without_cookies(client):
    res = _register(client, desktop=True)
    token = res.headers.get("X-Session-Token")
    assert res.status_code == 200 and token
    fresh = TestClient(app)  # no cookies at all
    me = fresh.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    # Bearer requests don't need the CSRF header; cookie requests still do.
    out = fresh.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"}, json={})
    assert out.status_code == 200
    assert fresh.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_web_sign_in_never_exposes_the_token(client):
    res = _register(client, desktop=False)
    assert res.status_code == 200 and "X-Session-Token" not in res.headers


def test_bad_bearer_is_rejected():
    assert TestClient(app).get("/api/auth/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_desktop_origins_allowed_for_cors():
    origins = get_settings().cors_origin_list
    assert "tauri://localhost" in origins and "http://tauri.localhost" in origins
