from datetime import datetime, timedelta, timezone

import pytest
from billing_support import paid_auth

from app.models import AgentTask, AgentTaskEvent, WorkJobEvent


def test_definition_history_filters_before_paging_and_bounds_each_event_stream(client, db_session):
    username, headers = paid_auth(client)
    response = client.post("/agents/definitions", headers=headers, json={"name": "History", "instructions": "Use evidence"})
    assert response.status_code == 201
    agent_id = response.json()["id"]
    stamp = datetime.now(timezone.utc)
    for index in range(503):
        db_session.add(AgentTask(
            id=f"paging-{index:04}", username=username, goal="Retained history", status="completed",
            input_json={"agent_definition": {"id": agent_id if index < 3 else "another-agent"}},
            created_at=stamp + timedelta(seconds=index),
        ))
    db_session.add(AgentTask(
        id="foreign-run", username="another-owner", goal="Private", status="completed",
        input_json={"agent_definition": {"id": agent_id}}, created_at=stamp + timedelta(days=1),
    ))
    for task_id in ("paging-0001", "paging-0002"):
        for index in range(205):
            db_session.add(AgentTaskEvent(
                task_id=task_id, username=username, event_type="progress", message=str(index), payload={},
            ))
    db_session.add(AgentTaskEvent(
        task_id="paging-0002", username="another-owner", event_type="private", message="Hidden", payload={},
    ))
    db_session.commit()
    url = f"/agents/definitions/{agent_id}/runs"
    page = client.get(url, headers=headers, params={"limit": 2}).json()["runs"]
    assert [row["id"] for row in page] == ["paging-0002", "paging-0001"]
    for row in page:
        assert [event["message"] for event in row["events"]] == [str(index) for index in range(5, 205)]
    next_page = client.get(url, headers=headers, params={"limit": 2, "offset": 2}).json()["runs"]
    assert [row["id"] for row in next_page] == ["paging-0000"]
    assert next_page[0]["events"] == []


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"offset": 100001}])
def test_definition_run_pagination_is_bounded(client, params):
    _, headers = paid_auth(client)
    response = client.get("/agents/definitions/missing/runs", headers=headers, params=params)
    assert response.status_code == 422


def test_definition_history_merges_work_and_legacy_before_paging(client, db_session):
    from types import SimpleNamespace

    from app.services import task_work
    username, headers = paid_auth(client)
    agent = client.post("/agents/definitions", headers=headers, json={
        "name": "Mixed history", "instructions": "Use evidence", "tools": [],
    }).json()
    stamp = datetime.now(timezone.utc)
    jobs = []
    for index in range(2):
        job = task_work.admit(db_session, username, SimpleNamespace(
            goal="Explain the evidence", project_id=None, approval_required=False, input={},
        ), agent_definition_id=agent["id"])
        job.created_at = stamp + timedelta(seconds=index * 2)
        for event_index in range(205):
            db_session.add(WorkJobEvent(job_id=job.id, username=username, event_type="progress",
                                       message=str(event_index), payload_json={}))
        db_session.add(WorkJobEvent(job_id=job.id, username="foreign", event_type="private",
                                   message="Hidden", payload_json={}))
        jobs.append(job)
    legacy = AgentTask(id="retained-middle", username=username, goal="Old run", status="completed",
                       input_json={"agent_definition": {"id": agent["id"]}},
                       created_at=stamp + timedelta(seconds=1))
    db_session.add(legacy)
    db_session.commit()
    url = f"/agents/definitions/{agent['id']}/runs"
    first = client.get(url, headers=headers, params={"limit": 2}).json()["runs"]
    assert [row["id"] for row in first] == [jobs[1].id, legacy.id]
    assert first[0]["work_job_id"] == jobs[1].id
    assert first[0]["output"] is None and first[0]["proof_available"] is False
    assert [event["message"] for event in first[0]["events"]] == [str(i) for i in range(5, 205)]
    last = client.get(url, headers=headers, params={"limit": 2, "offset": 2}).json()["runs"]
    assert [row["id"] for row in last] == [jobs[0].id]
    assert [event["message"] for event in last[0]["events"]] == [str(i) for i in range(5, 205)]
