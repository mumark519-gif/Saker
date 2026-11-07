from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.models import WorkJob, WorkMissionRun, WorkStep
from app.services import work_core, work_missions
from scripts.scheduler import run_scheduler_cycle


def _ready_event(client, db_session, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    hub = _project(client, headers)
    source = client.post("/work/jobs", headers=headers, json={
        "project_id": hub["id"], "goal": "Research the source company",
    }).json()
    mission = client.post("/work/missions", headers=headers, json={
        "project_id": hub["id"], "title": "Event follow-up", "objective": "Research follow-up",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    assert client.put(f"/work/missions/{mission['id']}/run-event", headers=headers,
                      json={"source_job_id": source["id"]}).status_code == 200
    row = db_session.get(WorkJob, source["id"])
    assert client.post(f"/work/jobs/{row.id}/run", headers=headers).json()["proof_available"] is True
    db_session.refresh(row)
    owner = row.username
    db_session.commit()
    return owner, mission["id"]


def test_simultaneous_event_admission_creates_one_run(client, db_session, monkeypatch):
    from app.database import SessionLocal
    owner, mission_id = _ready_event(client, db_session, monkeypatch)
    gate = Barrier(2)

    def admit():
        with SessionLocal() as session:
            gate.wait(timeout=10)
            return work_missions.process_run_event(session, owner, mission_id).id

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: admit(), range(2)))
    assert results[0] == results[1]
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 1


def test_stale_scheduler_session_cannot_admit_after_revocation(client, db_session, monkeypatch):
    from app.database import SessionLocal
    owner, mission_id = _ready_event(client, db_session, monkeypatch)
    with SessionLocal() as stale:
        snapshot = work_missions.owned_mission(stale, owner, mission_id)
        assert snapshot.policy_json.get("event_subscription")
        stale.commit()
        work_missions.configure_run_event(db_session, owner, mission_id, None)
        assert work_missions.process_run_event(stale, owner, mission_id) is None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 0


def test_run_event_requires_proof_and_deduplicates(client, db_session, monkeypatch):
    from copy import deepcopy

    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    username, headers = _auth(client)
    project = _project(client, headers)
    source = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Research the source company",
    }).json()
    mission = client.post("/work/missions", headers=headers, json={
        "project_id": project["id"], "title": "Follow up", "objective": "Prepare follow-up research",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    configured = client.put(f"/work/missions/{mission['id']}/run-event", headers=headers,
                            json={"source_job_id": source["id"]})
    assert configured.status_code == 200, configured.text
    owner = db_session.get(WorkJob, source["id"]).username
    assert work_missions.process_run_event(db_session, owner, mission["id"]) is None
    assert client.post(f"/work/jobs/{source['id']}/run", headers=headers).json()["proof_available"] is True
    row = db_session.get(WorkJob, source["id"])
    db_session.refresh(row)
    verified_proof = deepcopy(row.proof_json)
    row.status = "completed"
    row.proof_json = {"status": "completed", "verification": {"verified": False}}
    db_session.commit()
    assert work_missions.process_run_event(db_session, owner, mission["id"]) is None
    row = db_session.get(WorkJob, source["id"])
    row.proof_json = verified_proof
    db_session.commit()
    paused = client.post(f"/work/missions/{mission['id']}/state", headers=headers, json={"status": "paused"})
    assert paused.status_code == 200
    run_scheduler_cycle(db_session)
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission["id"]).count() == 0
    assert client.post(f"/work/missions/{mission['id']}/state", headers=headers,
                       json={"status": "active"}).status_code == 200
    run_scheduler_cycle(db_session)
    first = work_missions.process_run_event(db_session, owner, mission["id"])
    second = work_missions.process_run_event(db_session, owner, mission["id"])
    assert first.id == second.id
    assert first.goal.startswith("Prepare follow-up research\n\nMission success requirements:\n")
    assert "The Work Run completed with independent verification and Proof." in first.goal
    assert second.goal == first.goal
    assert first.status == "pending"
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission["id"]).count() == 1
    revoked = client.put(f"/work/missions/{mission['id']}/run-event", headers=headers, json={})
    assert revoked.status_code == 200
    assert work_missions.process_run_event(db_session, owner, mission["id"]) is None


def test_event_configuration_denies_other_owner_and_other_hub(client):
    _, owner = _auth(client)
    _, outsider = _auth(client)
    hub = _project(client, owner)
    other_hub = _project(client, owner)
    alien_hub = _project(client, outsider)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": hub["id"], "title": "Scoped follow-up", "objective": "Research in this Hub",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    endpoint = f"/work/missions/{mission['id']}/run-event"
    assert client.put(endpoint, json={}).status_code == 401
    assert client.put(endpoint, headers=outsider, json={}).status_code == 404
    for headers, project in [(owner, other_hub), (outsider, alien_hub)]:
        source = client.post("/work/jobs", headers=headers, json={
            "project_id": project["id"], "goal": "Research outside subscription scope",
        }).json()
        denied = client.put(endpoint, headers=owner, json={"source_job_id": source["id"]})
        assert denied.status_code == 404, denied.text
    snapshot = client.get(f"/work/missions/{mission['id']}", headers=owner).json()
    assert snapshot["event_subscription"] is None and snapshot["runs"] == []


def test_mission_evaluation_and_events_reject_corrupt_source_proof(client, db_session, monkeypatch):
    from copy import deepcopy

    owner, mission_id = _ready_event(client, db_session, monkeypatch)
    mission = work_missions.owned_mission(db_session, owner, mission_id)
    source_id = mission.policy_json["event_subscription"]["source_job_id"]
    source = db_session.get(WorkJob, source_id)
    original = deepcopy(source.proof_json)
    assert work_missions.evaluate_run(db_session, mission, source)["status"] == "met"
    original_hub, original_owner = mission.project_id, mission.username
    mission.project_id = "foreign-hub"
    assert work_missions.evaluate_run(db_session, mission, source)["status"] == "unmet"
    mission.project_id = original_hub
    mission.username = "foreign-owner"
    assert work_missions.evaluate_run(db_session, mission, source)["status"] == "unmet"
    mission.username = original_owner
    corruptions = [{"status": "completed", "verification": {"verified": True}}]
    for damage in ["identity", "verification", "steps", "observations"]:
        proof = deepcopy(original)
        if damage == "identity":
            proof["project_id"] = "foreign-hub"
        elif damage == "verification":
            proof["verification"]["verified"] = "true"
        elif damage == "steps":
            proof["steps"] = []
        else:
            proof["steps"][0]["observation_ids"] = ["foreign-observation"]
        corruptions.append(proof)
    for proof in corruptions:
        source.proof_json = proof
        db_session.commit()
        assert work_missions.evaluate_run(db_session, mission, source)["status"] == "unmet"
        assert work_missions.process_run_event(db_session, owner, mission_id) is None
        assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 0
    source.proof_json = original
    db_session.commit()
    step = db_session.query(WorkStep).filter_by(job_id=source_id, username=owner).first()
    original_verification = deepcopy(step.verification_json)
    for verification in (None, {**original_verification, "verified": False},
                         {**original_verification, "observation_id": "foreign-observation"}):
        step.verification_json = verification
        db_session.commit()
        assert work_missions.evaluate_run(db_session, mission, source)["status"] == "unmet"
        assert work_missions.process_run_event(db_session, owner, mission_id) is None
        assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 0
        db_session.refresh(step)
        assert step.verification_json == verification and step.status == "completed"
    step.verification_json = original_verification
    db_session.commit()
    assert work_missions.process_run_event(db_session, owner, mission_id) is not None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 1
