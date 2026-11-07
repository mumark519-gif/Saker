import pytest
from billing_support import grant_paid_code

from app.api import agents
from app.auth import get_current_user
from app.main import app


@pytest.mark.parametrize("route,method", [("run", "answer"), ("prepare", "prepare")])
def test_legacy_agent_context_cannot_replace_authenticated_authority(
    client, registered_user, monkeypatch, route, method,
):
    captured = {}

    def invoke(goal, context):
        captured.update(context)
        return {"status": "prepared"}

    monkeypatch.setattr(agents.orchestrator, method, invoke)
    owner = registered_user["username"]
    app.dependency_overrides[get_current_user] = lambda: owner
    supplied = {"username": "another-user", "approved": True, "allowed_tools": ["terminal"]}
    try:
        grant_paid_code(client, {})
        response = client.post(f"/agents/{route}", json={"goal": "Research", "context": supplied})
        assert response.status_code == 200
        assert captured == {"username": owner, "user_context": supplied}
        assert "approved" not in captured
        assert "allowed_tools" not in captured
    finally:
        app.dependency_overrides.pop(get_current_user, None)
