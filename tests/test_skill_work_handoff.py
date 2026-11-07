import pytest
from billing_support import grant_paid_code

from app.auth import get_current_user
from app.main import app
from app.models import AuditLogRecord, WorkJob, WorkJobEvent


def _grant_work(client, registered_user):
    login = client.post("/login", data={"username": registered_user["username"],
                                      "password": registered_user["password"]})
    assert login.status_code == 200, login.text
    grant_paid_code(client, {"Authorization": f"Bearer {login.json()['access_token']}"})


def test_enabled_skill_creates_owned_canonical_run_and_preserves_approval(client, registered_user, db_session):
    owner = registered_user["username"]
    app.dependency_overrides[get_current_user] = lambda: owner
    try:
        project = client.post("/projects", json={"name": "Research hub"}).json()
        path = "/v1/skills/deep-research"
        body = {"project_id": project["id"], "instruction": "Research annual revenue trends using cited sources"}
        assert client.post(path + "/work", json=body).status_code == 403
        assert client.put(path + "/installation", json={"enabled": True}).status_code == 200
        assert client.post(path + "/work", json=body).status_code == 403
        assert db_session.query(WorkJob).filter_by(username=owner).count() == 0
        _grant_work(client, registered_user)
        response = client.post(path + "/work", json=body)
        assert response.status_code == 201, response.text
        job = response.json()
        assert job["status"] == "pending"
        assert job["project_id"] == project["id"]
        assert job["proof_available"] is False
        assert job["permissions"] == {}
        assert client.get(f"/work/jobs/{job['id']}").status_code == 200
        selection = db_session.query(WorkJobEvent).filter_by(job_id=job["id"], event_type="SKILL_SELECTED").one()
        assert selection.payload_json["skill_version"] == "1.0.0"
        assert db_session.query(AuditLogRecord).filter_by(username=owner, event="skill.work_created").count() == 1
        assert db_session.query(WorkJob).filter_by(username=owner).count() == 1
        invalid = client.post(path + "/work", json={**body, "project_id": "not-owned"})
        assert invalid.status_code == 404
        assert db_session.query(WorkJob).filter_by(username=owner).count() == 1
        client.put(path + "/installation", json={"enabled": False})
        assert client.post(path + "/work", json=body).status_code == 403
        app.dependency_overrides[get_current_user] = lambda: "outsider"
        assert client.get(f"/work/jobs/{job['id']}").status_code == 404
        assert client.post(path + "/work", json=body).status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.parametrize("mutation", ["disabled", "removed", "version"])
def test_work_rechecks_skill_before_dispatch_and_resume(client, registered_user, db_session, monkeypatch, mutation):
    from app.models import Project, SkillInstallation, WorkStep
    from app.services import work_core
    from app.services.skill_service import create_skill_work

    owner = registered_user["username"]
    _grant_work(client, registered_user)
    project = Project(id="skill-project", username=owner, name="Skill project")
    installation = SkillInstallation(username=owner, skill_id="deep-research", enabled=1, installed_version="1.0.0")
    db_session.add_all([project, installation])
    db_session.commit()
    job = create_skill_work(db_session, owner, "deep-research", project.id, "Research revenue trends and cite sources")
    if mutation == "disabled":
        installation.enabled = 0
    elif mutation == "removed":
        db_session.delete(installation)
    else:
        installation.installed_version = "0.0.1"
    db_session.commit()

    def no_execution(*args, **kwargs):
        pytest.fail("Revoked skill dispatched a Work step")

    monkeypatch.setattr(work_core, "_execute_step", no_execution)
    monkeypatch.setattr(work_core, "_execute_parallel_read_tools", no_execution)
    assert work_core.run_job(db_session, job).status == "blocked"
    assert work_core.resume_job(db_session, job).status == "blocked"
    assert db_session.query(WorkJobEvent).filter_by(job_id=job.id, event_type="SKILL_AUTHORIZATION_REQUIRED").count() == 1
    assert all(step.attempts == 0 for step in db_session.query(WorkStep).filter_by(job_id=job.id))
    # Re-enabling the original version permits recovery without fabricating completion.
    if mutation == "removed":
        installation = SkillInstallation(username=owner, skill_id="deep-research")
        db_session.add(installation)
    installation.enabled = 1
    installation.installed_version = "1.0.0"
    db_session.commit()
    assert work_core._skill_authorized(db_session, job) is True
    assert job.status == "blocked"


def test_skill_revoked_between_steps_stops_next_dispatch(client, registered_user, db_session, monkeypatch):
    from app.models import Project, SkillInstallation, WorkStep
    from app.services import work_core
    from app.services.skill_service import create_skill_work

    owner = registered_user["username"]
    _grant_work(client, registered_user)
    db_session.add_all([
        Project(id="between-steps", username=owner, name="Between steps"),
        SkillInstallation(username=owner, skill_id="deep-research", enabled=1, installed_version="1.0.0"),
    ])
    db_session.commit()
    job = create_skill_work(db_session, owner, "deep-research", "between-steps", "Research the company and produce a cited report")
    steps = db_session.query(WorkStep).filter_by(job_id=job.id).order_by(WorkStep.position).all()
    assert len(steps) >= 2
    # Prevent parallel batching so the test covers two separate dispatches.
    monkeypatch.setattr(work_core, "PARALLEL_READ_TOOLS", set())
    calls = []

    def execute(db, run, step):
        calls.append(step.id)
        step.status = "completed"
        db.get(SkillInstallation, (owner, "deep-research")).enabled = 0
        db.commit()
        return True

    monkeypatch.setattr(work_core, "_execute_step", execute)
    assert work_core.run_job(db_session, job).status == "blocked"
    assert calls == [steps[0].id]
    assert steps[1].status == "pending"
