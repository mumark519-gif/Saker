"""A webhook may trigger only a bounded, owner-configured canonical Mission."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from types import SimpleNamespace

import pytest
from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.models import WorkJob, WorkMission, WorkMissionRun
from app.services import work_core, work_missions


def _configured(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Bounded event briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    token = client.post(f"/work/missions/{mission['id']}/webhook", headers=owner,
                        json={"max_runs": 1}).json()["token"]
    return mission["id"], token, owner


@pytest.mark.parametrize("replay", [False, True])
def test_concurrent_webhooks_preserve_cap_and_replay(client, monkeypatch, db_session, replay):
    mission_id, token, _ = _configured(client, monkeypatch)
    ready = Barrier(2)
    compare = work_missions.hmac.compare_digest

    def simultaneous(a, b):
        result = compare(a, b)
        ready.wait(timeout=10)
        return result

    monkeypatch.setattr(work_missions, "hmac", SimpleNamespace(compare_digest=simultaneous))
    path = f"/work/mission-hooks/{mission_id}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(client.post, path, headers={
            "X-Falcon-Webhook-Token": token,
            "X-Falcon-Event-ID": "event-1" if replay else f"event-{i}",
        }) for i in range(2)]
        responses = [future.result(timeout=20) for future in futures]
    assert sorted(response.status_code for response in responses) == ([202, 202] if replay else [202, 409])
    if replay:
        assert responses[0].json()["run_id"] == responses[1].json()["run_id"]
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 1
    assert db_session.query(WorkJob).count() == 1


def test_webhook_replay_releases_mutation_transaction(client, monkeypatch, db_session):
    mission_id, token, _ = _configured(client, monkeypatch)
    first = work_missions.trigger_webhook_run(db_session, mission_id, token, "same-event")
    first_id = first.id
    replay = work_missions.trigger_webhook_run(db_session, mission_id, token, "same-event")
    assert not db_session.in_transaction()
    assert replay.id == first_id
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 1


def test_revoked_token_cannot_finish_inflight_webhook_validation(client, monkeypatch, db_session):
    mission_id, token, owner = _configured(client, monkeypatch)
    entered, release = Event(), Event()
    compare = work_missions.hmac.compare_digest

    def delayed(a, b):
        result = compare(a, b)
        entered.set()
        assert release.wait(15)
        return result

    monkeypatch.setattr(work_missions, "hmac", SimpleNamespace(compare_digest=delayed))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, f"/work/mission-hooks/{mission_id}", headers={
            "X-Falcon-Webhook-Token": token, "X-Falcon-Event-ID": "revoked-event",
        })
        try:
            assert entered.wait(10)
            assert client.delete(f"/work/missions/{mission_id}/webhook", headers=owner).status_code == 204
        finally:
            release.set()
        assert future.result(timeout=20).status_code == 401
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 0
    assert db_session.query(WorkJob).count() == 0


def test_different_scheduled_keys_cannot_exceed_cap_concurrently(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    created = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Bounded scheduled briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
        "schedule_cron": "0 9 * * *", "max_scheduled_runs": 1,
    })
    assert created.status_code == 201, created.text
    mission_id = created.json()["id"]
    ready = Barrier(2)
    owned = work_missions.owned_mission

    def simultaneous(db, username, identifier, *, lock=False):
        if lock and identifier == mission_id:
            ready.wait(timeout=10)
        return owned(db, username, identifier, lock=lock)

    monkeypatch.setattr(work_missions, "owned_mission", simultaneous)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(client.post, f"/work/missions/{mission_id}/runs", headers=owner,
                               json={"trigger_key": f"schedule:due-{index}"}) for index in range(2)]
        responses = [future.result(timeout=20) for future in futures]
    assert sorted(response.status_code for response in responses) == [201, 409]
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 1
    assert db_session.query(WorkJob).count() == 1


def test_mission_webhook_replay_cap_rotation_and_revocation(client, db_session, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Webhook briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    mission_id = mission["id"]
    path = f"/work/mission-hooks/{mission_id}"
    assert client.post(path, headers={"X-Falcon-Event-ID": "event-1"}).status_code == 401
    configured = client.post(f"/work/missions/{mission_id}/webhook", headers=owner,
                             json={"max_runs": 1})
    assert configured.status_code == 200, configured.text
    assert configured.headers["Cache-Control"] == "no-store"
    token = configured.json()["token"]
    assert len(token) >= 32
    assert db_session.get(WorkMission, mission_id).webhook_secret_hash != token
    headers = {"X-Falcon-Webhook-Token": token, "X-Falcon-Event-ID": "event-1"}
    assert client.post(path, headers={**headers, "X-Falcon-Webhook-Token": "wrong"}).status_code == 401
    first = client.post(path, headers=headers)
    replay = client.post(path, headers=headers)
    assert first.status_code == replay.status_code == 202
    assert first.json()["run_id"] == replay.json()["run_id"]
    assert client.post(path, headers={**headers, "X-Falcon-Event-ID": "event-2"}).status_code == 409
    executed = work_missions.process_next_mission_run(db_session)
    assert executed is not None and executed.id == first.json()["run_id"]
    assert executed.status == "completed" and executed.proof_json
    rotated = client.post(f"/work/missions/{mission_id}/webhook", headers=owner,
                          json={"max_runs": 2}).json()["token"]
    assert rotated != token
    assert client.post(path, headers={**headers, "X-Falcon-Event-ID": "event-3"}).status_code == 401
    assert client.post(path, headers={"X-Falcon-Webhook-Token": rotated,
                                      "X-Falcon-Event-ID": "event-3"}).status_code == 202
    assert client.delete(f"/work/missions/{mission_id}/webhook", headers=owner).status_code == 204
    assert client.post(path, headers={"X-Falcon-Webhook-Token": rotated,
                                      "X-Falcon-Event-ID": "event-4"}).status_code == 401
