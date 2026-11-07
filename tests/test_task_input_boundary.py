import pytest
from billing_support import grant_paid_code

from app.auth import get_current_user
from app.main import app
from app.models import AgentTask
from app.services import task_service


@pytest.mark.parametrize("field", ["agent_definition", "workflow"])
def test_generic_task_rejects_internal_dispatch_fields(client, registered_user, db_session, field):
    owner = registered_user["username"]
    app.dependency_overrides[get_current_user] = lambda: owner
    try:
        response = client.post("/tasks", json={"goal": "Research", "input": {field: {}}})
        assert response.status_code == 422
        assert db_session.query(AgentTask).filter_by(username=owner).count() == 0
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_generic_task_preserves_owner_and_nests_client_context(client, registered_user, db_session, monkeypatch):
    login = client.post(
        "/login", data={"username": registered_user["username"], "password": registered_user["password"]}
    )
    assert login.status_code == 200
    grant_paid_code(client, {"Authorization": f"Bearer {login.json()['access_token']}"})
    captured = {}

    def answer(goal, context):
        captured.update(context)
        return {"status": "complete", "response": "Answer"}

    monkeypatch.setattr(task_service.orchestrator, "answer", answer)
    supplied = {"username": "another-user", "approved": True}
    owner = registered_user["username"]
    task = task_service.enqueue(db_session, owner, "Research", input_data=supplied)
    task_service.run_task(db_session, task)
    assert captured == {"username": owner, "user_context": supplied}
