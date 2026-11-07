from datetime import datetime, timedelta, timezone

from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.services import work_core
from app.services.runtime_heartbeat import record_heartbeat, worker_availability


def test_public_worker_status_handles_replicas_staleness_and_clock_skew(db_session):
    now = datetime(2026, 10, 1, tzinfo=timezone.utc)
    assert worker_availability(db_session, now=now) == {"status": "missing", "observed_at": None}
    record_heartbeat(db_session, "private-worker", "worker", "error", 2,
                     error_type="PrivateException", observed_at=now)
    assert worker_availability(db_session, now=now)["status"] == "error"
    record_heartbeat(db_session, "healthy-replica", "worker", "busy", 5,
                     observed_at=now - timedelta(seconds=10))
    status = worker_availability(db_session, now=now)
    assert status["status"] == "available"
    assert set(status) == {"status", "observed_at"}
    assert worker_availability(db_session, now=now + timedelta(seconds=61))["status"] == "stale"
    record_heartbeat(db_session, "future-clock", "worker", "idle", 3,
                     observed_at=now + timedelta(minutes=5))
    assert worker_availability(db_session, now=now + timedelta(seconds=61))["status"] == "unknown"


def test_owner_run_detail_has_safe_status_without_mutating_queue(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Prepare a verified summary.",
    }).json()
    endpoint = f"/work/jobs/{created['id']}"
    detail = client.get(endpoint, headers=headers)
    assert detail.json()["execution_service"]["status"] == "missing"
    record_heartbeat(db_session, "private-instance", "worker", "idle", 3,
                     error_type="PrivateProviderException")
    detail = client.get(endpoint, headers=headers)
    assert detail.json()["execution_service"]["status"] == "available"
    assert detail.json()["status"] == "pending" and not detail.json()["proof_available"]
    assert "private-instance" not in detail.text and "PrivateProviderException" not in detail.text
    assert "execution_service" not in client.get("/work/jobs", headers=headers).json()["jobs"][0]
    assert client.get(endpoint).status_code == 401
    _, other = _auth(client)
    assert client.get(endpoint, headers=other).status_code == 404
