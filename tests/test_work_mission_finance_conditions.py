from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier
from uuid import uuid4

from billing_support import paid_auth as _auth
from test_work_core import _project

from app.models import FinanceAlert, FinanceAlertEvent, Project, WorkMissionRun
from app.services import work_missions
from scripts.scheduler import run_scheduler_cycle


def _setup(client, db):
    _, headers = _auth(client)
    hub = _project(client, headers)
    mission = client.post("/work/missions", headers=headers, json={
        "project_id": hub["id"], "title": "Threshold research", "objective": "Prepare risk research",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    row = work_missions.owned_mission(db, db.query(Project).filter_by(id=hub['id']).one().username, mission['id'])
    owner = row.username
    alert = FinanceAlert(id=uuid4().hex, username=owner, symbol="NVDA", asset_type="stock",
                         condition="above", threshold=100, label="Research threshold")
    db.add(alert)
    db.commit()
    return owner, headers, mission["id"], alert.id


def _event(db, owner, alert_id, kind="triggered"):
    event = FinanceAlertEvent(alert_id=alert_id, username=owner, event_type=kind,
                              observed_value=110, threshold=100, message="Untrusted provider text",
                              source_json={"as_of": "2026-10-01T00:00:00Z"})
    db.add(event)
    db.commit()
    return event.id


def test_real_evaluator_scheduler_dispatches_once_and_stale_data_cannot_dispatch(client, db_session, monkeypatch):
    from test_finance_monitoring import _provider

    from app.finance import monitoring
    owner, headers, mission_id, alert_id = _setup(client, db_session)
    endpoint = f"/work/missions/{mission_id}/finance-condition"
    assert client.put(endpoint, headers=headers, json={"alert_id": alert_id}).status_code == 200
    monkeypatch.setattr(monitoring, "create_finance_data_provider", _provider)
    stale_results = run_scheduler_cycle(db_session, now=datetime(2026, 10, 1, tzinfo=timezone.utc))
    assert stale_results[0]["event"]["type"] == "error"
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 0
    alert = db_session.get(FinanceAlert, alert_id)
    alert.next_check_at = None
    db_session.commit()
    fresh_results = run_scheduler_cycle(db_session, now=datetime(2026, 9, 4, tzinfo=timezone.utc))
    assert fresh_results[0]["event"]["type"] == "triggered"
    run_scheduler_cycle(db_session, now=datetime(2026, 9, 4, tzinfo=timezone.utc))
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 1


def test_concurrent_condition_admission_deduplicates(client, db_session):
    from app.database import SessionLocal
    owner, headers, mission_id, alert_id = _setup(client, db_session)
    assert client.put(f"/work/missions/{mission_id}/finance-condition", headers=headers,
                      json={"alert_id": alert_id, "max_runs": 2}).status_code == 200
    _event(db_session, owner, alert_id)
    gate = Barrier(2)

    def admit(_):
        with SessionLocal() as session:
            gate.wait(timeout=10)
            return work_missions.process_finance_condition(session, owner, mission_id).id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(admit, range(2)))
    assert ids[0] == ids[1]
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 1


def test_stale_condition_session_cannot_admit_after_committed_revocation(client, db_session):
    from app.database import SessionLocal
    owner, headers, mission_id, alert_id = _setup(client, db_session)
    assert client.put(f"/work/missions/{mission_id}/finance-condition", headers=headers,
                      json={"alert_id": alert_id}).status_code == 200
    _event(db_session, owner, alert_id)
    with SessionLocal() as stale:
        assert work_missions.owned_mission(stale, owner, mission_id).policy_json["finance_condition"]
        stale.commit()
        work_missions.configure_finance_condition(db_session, owner, mission_id, None)
        assert work_missions.process_finance_condition(stale, owner, mission_id) is None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 0


def test_condition_only_future_triggered_events_coalesce_and_cap(client, db_session):
    owner, headers, mission_id, alert_id = _setup(client, db_session)
    _event(db_session, owner, alert_id)
    endpoint = f"/work/missions/{mission_id}/finance-condition"
    response = client.put(endpoint, headers=headers, json={"alert_id": alert_id, "max_runs": 1})
    assert response.status_code == 200, response.text
    assert work_missions.process_finance_condition(db_session, owner, mission_id) is None
    _event(db_session, owner, alert_id, "error")
    assert work_missions.process_finance_condition(db_session, owner, mission_id) is None
    _event(db_session, owner, alert_id)
    latest = _event(db_session, owner, alert_id)
    job = work_missions.process_finance_condition(db_session, owner, mission_id)
    assert job.goal.startswith("Prepare risk research\n\nMission success requirements:\n")
    assert "The Work Run completed with independent verification and Proof." in job.goal
    assert "Untrusted provider text" not in job.goal
    assert job.status == "pending"
    link = db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).one()
    assert link.trigger_key.endswith(":" + str(latest))
    _event(db_session, owner, alert_id)
    assert work_missions.process_finance_condition(db_session, owner, mission_id) is None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 1


def test_condition_pause_revoke_and_foreign_alert_denial(client, db_session):
    owner, headers, mission_id, alert_id = _setup(client, db_session)
    _, alien_headers, _, alien_alert = _setup(client, db_session)
    endpoint = f"/work/missions/{mission_id}/finance-condition"
    assert client.put(endpoint, json={}).status_code == 401
    assert client.put(endpoint, headers=alien_headers, json={}).status_code == 404
    assert client.put(endpoint, headers=headers, json={"alert_id": alien_alert}).status_code == 404
    assert client.put(endpoint, headers=headers, json={"alert_id": alert_id}).status_code == 200
    assert client.post(f"/work/missions/{mission_id}/state", headers=headers, json={"status": "paused"}).status_code == 200
    _event(db_session, owner, alert_id)
    assert work_missions.process_finance_condition(db_session, owner, mission_id) is None
    assert client.put(endpoint, headers=headers, json={}).status_code == 200
    assert client.post(f"/work/missions/{mission_id}/state", headers=headers, json={"status": "active"}).status_code == 200
    assert work_missions.process_finance_condition(db_session, owner, mission_id) is None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 0
