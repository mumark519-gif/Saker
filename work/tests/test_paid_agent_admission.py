"""Legacy HTTP execution must not bypass canonical paid admission policy."""

import pytest
from auth_support import _auth
from billing_support import grant_paid_code, reach_limit

from app.api import agents
from app.models import AgentTask, AgentTaskEvent, ScheduledTask, WorkApproval, WorkJob
from app.services import task_work


@pytest.mark.parametrize("prefix", ["", "/api/v1"])
@pytest.mark.parametrize(
    "path,body",
    [
        ("/agents/run", {"goal": "Research a supplier"}),
        ("/agents/prepare", {"goal": "Research a supplier"}),
        ("/tasks", {"goal": "Research a supplier"}),
        ("/tasks/schedules", {"goal": "Research a supplier", "cron": "0 9 * * *"}),
    ],
)
def test_free_legacy_execution_denied_before_provider_or_persistence(
    client, db_session, monkeypatch, prefix, path, body
):
    _, headers = _auth(client)
    reach_limit(monkeypatch)

    def forbidden(*args, **kwargs):
        raise AssertionError("Execution started before paid admission")

    monkeypatch.setattr(agents.orchestrator, "answer", forbidden)
    monkeypatch.setattr(agents.orchestrator, "prepare", forbidden)
    monkeypatch.setattr(task_work, "create_job", forbidden)
    response = client.post(prefix + path, headers=headers, json=body)
    assert response.status_code == 429, response.text
    for model in [AgentTask, AgentTaskEvent, ScheduledTask]:
        assert db_session.query(model).count() == 0


@pytest.mark.parametrize("prefix", ["", "/api/v1"])
def test_free_saved_agent_denied_but_configuration_and_history_remain_available(
    client, db_session, monkeypatch, prefix
):
    _, headers = _auth(client)
    reach_limit(monkeypatch)
    response = client.post(
        prefix + "/agents/definitions",
        headers=headers,
        json={"name": "Researcher", "instructions": "Use sourced evidence."},
    )
    assert response.status_code == 201, response.text
    agent_id = response.json()["id"]

    def forbidden(*args, **kwargs):
        raise AssertionError("Agent queued before paid admission")

    monkeypatch.setattr(task_work, "admit", forbidden)
    response = client.post(
        prefix + f"/agents/definitions/{agent_id}/runs", headers=headers, json={"goal": "Research a supplier"}
    )
    assert response.status_code == 429, response.text
    assert db_session.query(AgentTask).count() == 0
    assert db_session.query(WorkJob).count() == 0
    assert client.get(prefix + f"/agents/definitions/{agent_id}/runs", headers=headers).json() == {"runs": []}
    assert (
        client.post(prefix + "/agents/definitions/missing/runs", headers=headers, json={"goal": "Research"}).status_code
        == 404
    )
    assert client.delete(prefix + f"/agents/definitions/{agent_id}", headers=headers).status_code == 204


@pytest.mark.parametrize("prefix", ["", "/api/v1"])
def test_task_downgrade_denies_approval_without_mutation_but_allows_cancellation(
    client, db_session, monkeypatch, prefix
):
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    created = client.post(prefix + "/tasks", headers=headers, json={"goal": "Research", "approval_required": True})
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    reach_limit(monkeypatch)
    db_session.commit()

    def forbidden(*args, **kwargs):
        raise AssertionError("Downgraded approval dispatched execution")

    monkeypatch.setattr(task_work, "grant_approval", forbidden)
    response = client.post(prefix + f"/tasks/{task_id}/approve", headers=headers)
    assert response.status_code == 429, response.text
    task = db_session.get(WorkJob, task_id)
    assert task.status == "waiting_approval"
    assert db_session.query(WorkApproval).filter_by(job_id=task_id, status="granted").count() == 0
    assert client.get(prefix + f"/tasks/{task_id}", headers=headers).status_code == 200
    assert client.post(prefix + f"/tasks/{task_id}/cancel", headers=headers).json()["status"] == "cancelled"
    assert client.post(prefix + "/tasks/missing/approve", headers=headers).status_code == 404
