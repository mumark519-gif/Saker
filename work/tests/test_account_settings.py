"""Account summary for the account menu, and saved instructions reaching the agent."""
from auth_support import _auth

from app.database import SessionLocal
from app.services.work_modes import instructions_prompt


def test_account_me_returns_menu_summary(client):
    username, headers = _auth(client)
    response = client.get("/account/me", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["username"] == username
    assert body["email"].endswith("@example.com")
    assert body["mfa_enabled"] is False
    assert isinstance(body["plan"], str) and body["plan"]


def test_account_me_requires_sign_in(client):
    assert client.get("/account/me").status_code == 401


def test_saved_instructions_are_added_to_the_agent_prompt(client):
    username, headers = _auth(client)
    with SessionLocal() as db:
        assert instructions_prompt(db, username) == ""
    saved = client.put("/preferences", headers=headers, json={"custom_instructions": "Lead with the recommendation."})
    assert saved.status_code == 200, saved.text
    with SessionLocal() as db:
        prompt = instructions_prompt(db, username)
    assert "Lead with the recommendation." in prompt
    assert "never grant tools" in prompt
