"""Work for me (autonomous) and Work with me (together), including mid-run switching."""
from auth_support import _auth
from test_work_core import _project, _verified_plan

from app.models import WorkApproval, WorkJob, WorkJobEvent
from app.services import work_core


def _create(client, headers, project_id, mode=None):
    body = {"project_id": project_id, "goal": "Prepare a verified project summary."}
    if mode:
        body["mode"] = mode
    response = client.post("/work/jobs", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_default_mode_is_work_for_me_and_runs_without_reviews(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _create(client, headers, project["id"])
    assert job["mode"] == "autonomous" and job["guidance"] == []
    done = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert done["status"] == "completed" and done["proof_available"] is True
    assert done["approvals"] == []


def test_work_with_me_asks_before_each_substantive_step_and_still_proves(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _create(client, headers, project["id"], mode="together")
    assert job["mode"] == "together"
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert waiting["status"] == "waiting_approval"
    step = next(item for item in waiting["steps"] if item["id"] == waiting["current_step_id"])
    assert step["kind"] == "reasoning"
    approval = waiting["approvals"][0]
    granted = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers,
                          json={"scope_hash": approval["scope_hash"]})
    assert granted.status_code == 200, granted.text
    finished = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    # Verification and synthesis run on their own: proof is never weakened by together mode.
    assert finished["status"] == "completed" and finished["proof_available"] is True


def test_switching_to_work_for_me_mid_run_releases_only_mode_reviews(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _create(client, headers, project["id"], mode="together")
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert waiting["status"] == "waiting_approval"
    switched = client.post(f"/work/jobs/{job['id']}/mode", headers=headers, json={"mode": "autonomous"})
    assert switched.status_code == 200, switched.text
    body = switched.json()
    assert body["change"]["previous"] == "together" and body["change"]["resume"] is True
    assert body["job"]["mode"] == "autonomous"
    assert body["job"]["status"] == "completed" and body["job"]["proof_available"] is True
    assert db_session.query(WorkApproval).filter_by(job_id=job["id"], status="pending").count() == 0
    events = [row.event_type for row in db_session.query(WorkJobEvent).filter_by(job_id=job["id"])]
    assert "MODE_CHANGED" in events


def test_switching_modes_never_removes_policy_approvals(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _create(client, headers, project["id"])
    # An external action requires approval by policy, whatever the mode.
    from app.intelligence.planning import ExecutionPlan, PlanStep

    def action_plan(goal, *_args, **_kwargs):
        act = PlanStep(id="act", action="Send update", kind="action", tool="email.send")
        return ExecutionPlan(id="plan", goal=goal, steps=[act], success_criteria=["sent"])

    monkeypatch.setattr(work_core.planner, "create", action_plan)
    job = _create(client, headers, project["id"])
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert waiting["status"] == "waiting_approval"
    to_together = client.post(f"/work/jobs/{job['id']}/mode", headers=headers, json={"mode": "together"}).json()
    back = client.post(f"/work/jobs/{job['id']}/mode", headers=headers, json={"mode": "autonomous"}).json()
    assert to_together["change"]["resume"] is False
    assert back["change"]["resume"] is False and back["job"]["status"] == "waiting_approval"


def test_guidance_steers_remaining_steps_and_is_owner_scoped(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    _, outsider = _auth(client)
    project = _project(client, headers)
    job = _create(client, headers, project["id"], mode="together")
    client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    added = client.post(f"/work/jobs/{job['id']}/guidance", headers=headers,
                        json={"text": "  Use only official   sources. "})
    assert added.status_code == 201, added.text
    assert added.json()["guidance"][0]["text"] == "Use only official sources."
    assert client.post(f"/work/jobs/{job['id']}/guidance", headers=outsider,
                       json={"text": "hijack"}).status_code == 404
    row = db_session.get(WorkJob, job["id"])
    db_session.refresh(row)
    from app.services.work_modes import guidance_prompt

    assert "Use only official sources." in guidance_prompt(row)
    assert "not tool, approval or permission grants" in guidance_prompt(row)


def test_mode_validation_and_terminal_jobs(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    bad = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Summarize.", "mode": "copilot"})
    assert bad.status_code == 422
    job = _create(client, headers, project["id"])
    client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert client.post(f"/work/jobs/{job['id']}/mode", headers=headers,
                       json={"mode": "together"}).status_code == 409
    assert client.post(f"/work/jobs/{job['id']}/guidance", headers=headers,
                       json={"text": "Too late"}).status_code == 409


def test_reliability_metrics_count_only_proven_completions(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _create(client, headers, project["id"])
    client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    other = _create(client, headers, project["id"])
    client.post(f"/work/jobs/{other['id']}/cancel", headers=headers)
    metrics = client.get("/work/metrics", headers=headers).json()
    assert metrics["completed_with_proof"] == 1 and metrics["cancelled"] == 1
    assert metrics["proven_success_rate"] == 1.0
