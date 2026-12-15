from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _register(username: str, password: str = "testpassword") -> dict[str, str]:
    response = client.post(
        "/register",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    login = client.post(
        "/login",
        data={"username": username, "password": password},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_preferences_round_trip_on_root_and_v1():
    headers = _register("prefs_owner")

    empty = client.get("/preferences", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["custom_instructions"] == ""

    saved = client.put(
        "/preferences",
        headers=headers,
        json={"custom_instructions": "Prefer concise answers with sources."},
    )
    assert saved.status_code == 200
    assert saved.json()["custom_instructions"] == "Prefer concise answers with sources."
    assert saved.json()["updated_at"]

    again = client.get("/api/v1/preferences", headers=headers)
    assert again.status_code == 200
    assert again.json()["custom_instructions"] == "Prefer concise answers with sources."

    cleared = client.put("/api/v1/preferences", headers=headers, json={"custom_instructions": "  "})
    assert cleared.status_code == 200
    assert cleared.json()["custom_instructions"] == ""


def test_preferences_reject_oversized_and_unauthenticated():
    headers = _register("prefs_limits")
    oversized = "x" * 4001
    response = client.put("/preferences", headers=headers, json={"custom_instructions": oversized})
    assert response.status_code == 422

    assert client.get("/preferences").status_code in {401, 403}



def test_reply_language_is_saved_and_reaches_the_prompt():
    from app.database import SessionLocal
    from app.services.work_modes import instructions_prompt

    headers = _register("prefs_language")
    bad = client.put("/preferences", json={"custom_instructions": "", "reply_language": "Klingon"}, headers=headers)
    assert bad.status_code == 422
    r = client.put("/preferences", json={"custom_instructions": "Be brief.", "reply_language": "Urdu"}, headers=headers)
    assert r.status_code == 200 and r.json()["reply_language"] == "Urdu"
    assert client.get("/preferences", headers=headers).json()["reply_language"] == "Urdu"
    # Saving instructions alone keeps the language.
    client.put("/preferences", json={"custom_instructions": "Be brief."}, headers=headers)
    with SessionLocal() as db:
        text = instructions_prompt(db, "prefs_language")
    assert "in Urdu" in text and "Be brief." in text
