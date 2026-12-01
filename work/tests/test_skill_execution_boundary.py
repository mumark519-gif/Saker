"""Skills must preserve authenticated authority and truthful execution outcomes."""

import pytest

from app.auth import get_current_user
from app.main import app
from app.services import skill_service


def test_skill_context_cannot_replace_identity_or_tool_metadata(client, monkeypatch, registered_user):
    captured = {}

    def answer(instruction, context):
        captured.update(context)
        return {"status": "complete", "response": "Analysis", "execution": {"executed": False}}

    monkeypatch.setattr(skill_service.orchestrator, "answer", answer)
    app.dependency_overrides[get_current_user] = lambda: registered_user["username"]
    try:
        assert client.put("/v1/skills/deep-research/installation", json={"enabled": True}).status_code == 200
        response = client.post("/v1/skills/deep-research/run", json={
            "instruction": "Research the supplied topic",
            "context": {"username": "other-owner", "skill_id": "coding-agent",
                        "skill_tools": ["terminal"], "approved": True},
        })
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    assert response.status_code == 200, response.text
    assert captured["username"] == registered_user["username"]
    assert captured["skill_id"] == "deep-research"
    assert "terminal" not in captured["skill_tools"]
    assert "approved" not in captured
    assert response.json()["status"] == "response_generated"
    assert response.json()["execution_performed"] is False


@pytest.mark.parametrize("result", [
    {"status": "error", "error": "private-provider-detail"},
    {"status": "complete", "error": "private-provider-detail"},
    {"status": "running"}, None,
])
def test_skill_does_not_report_failed_or_unconfirmed_result_as_completed(monkeypatch, result):
    monkeypatch.setattr(skill_service.orchestrator, "answer", lambda *args: result)
    with pytest.raises(skill_service.SkillExecutionError) as caught:
        skill_service.execute_skill("deep-research", "Research", username="owner")
    assert "private-provider-detail" not in str(caught.value)


@pytest.mark.parametrize("execution", [
    {"executed": True, "success": True},
    {"executed": "true"},
    {"executed": 1},
    {"executed": 0},
    [],
    "",
    ["external-action-completed"],
])
def test_response_only_skill_rejects_upstream_execution_claim(monkeypatch, execution):
    monkeypatch.setattr(skill_service.orchestrator, "answer", lambda *args: {
        "status": "complete", "response": "Claimed result", "execution": execution,
    })
    with pytest.raises(skill_service.SkillExecutionError, match="Use a Work task"):
        skill_service.execute_skill("deep-research", "Research", username="owner")


def test_skill_enablement_is_persistent_isolated_and_revocable(client, registered_user, monkeypatch, db_session):
    from app.models import AuditLogRecord, SkillInstallation
    calls = []
    monkeypatch.setattr(skill_service.orchestrator, "answer", lambda *args: calls.append(args) or {
        "status": "complete", "execution": {"executed": False}, "response": "Answer"})
    owner = registered_user["username"]
    app.dependency_overrides[get_current_user] = lambda: owner
    path = "/v1/skills/deep-research"
    try:
        assert client.post(path + "/run", json={"instruction": "Research"}).status_code == 403
        enabled = client.put(path + "/installation", json={"enabled": True})
        assert enabled.status_code == 200
        assert enabled.json()["skill"]["installed_version"] == "1.0.0"
        assert client.get(path).json()["skill"]["enabled"] is True
        assert client.post(path + "/run", json={"instruction": "Research"}).status_code == 200
        installation = db_session.get(SkillInstallation, (owner, "deep-research"))
        installation.installed_version = "0.0.1"
        db_session.commit()
        outdated = client.post(path + "/run", json={"instruction": "Research"})
        assert outdated.status_code == 403
        assert "current skill version" in outdated.json()["detail"]
        assert len(calls) == 1
        assert client.put(path + "/installation", json={"enabled": True}).status_code == 200
        app.dependency_overrides[get_current_user] = lambda: "other-account"
        assert client.get(path).json()["skill"]["enabled"] is False
        assert client.post(path + "/run", json={"instruction": "Research"}).status_code == 403
        app.dependency_overrides[get_current_user] = lambda: owner
        assert client.put(path + "/installation", json={"enabled": False}).status_code == 200
        assert client.post(path + "/run", json={"instruction": "Research"}).status_code == 403
        assert len(calls) == 1
        assert db_session.get(SkillInstallation, (owner, "deep-research")).enabled == 0
        events = db_session.query(AuditLogRecord).filter_by(username=owner).all()
        assert {"skill.enabled", "skill.disabled"} <= {event.event for event in events}
    finally:
        app.dependency_overrides.pop(get_current_user, None)
