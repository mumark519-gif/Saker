from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Event

from app.services.runtime_heartbeat import HeartbeatLoop, record_heartbeat, runtime_status


def test_runtime_status_tracks_missing_fresh_stale_and_errors(db_session):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert runtime_status(db_session, now=now)["roles"]["worker"]["status"] == "missing"
    record_heartbeat(db_session, "worker-one", "worker", "busy", 2, observed_at=now)
    record_heartbeat(db_session, "scheduler-one", "scheduler", "idle", 5, observed_at=now)
    report = runtime_status(db_session, now=now)
    assert report["healthy"] is True
    assert report["roles"]["worker"]["cycles"] == 2
    assert runtime_status(db_session, now=now + timedelta(seconds=61))["roles"]["worker"]["status"] == "stale"
    record_heartbeat(db_session, "worker-one", "worker", "error", 2, error_type="RuntimeError", observed_at=now)
    report = runtime_status(db_session, now=now)
    assert report["healthy"] is False
    assert report["roles"]["worker"]["last_error_type"] == "RuntimeError"


def test_runtime_endpoint_requires_platform_admin(client, monkeypatch):
    from app.api import admin

    assert client.get("/admin/runtime").status_code == 401
    username = "runtime-operator"
    assert client.post("/register", json={"username": username, "email": "runtime@example.com", "password": "LongPassword123!"}).status_code == 200
    login = client.post("/login", data={"username": username, "password": "LongPassword123!"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/admin/runtime", headers=headers).status_code == 403
    monkeypatch.setattr(admin, "settings", replace(admin.settings, platform_admin_users=(username,)))
    report = client.get("/admin/runtime", headers=headers)
    assert report.status_code == 200
    assert report.json()["healthy"] is False
    assert report.json()["roles"]["scheduler"]["status"] == "missing"


def test_busy_heartbeat_renews_during_long_cycle(monkeypatch):
    from app.services import runtime_heartbeat

    renewed = Event()
    calls = []

    def capture(_db, _instance_id, _role, phase, _cycles, *, error_type=None):
        calls.append((phase, error_type))
        if len(calls) >= 2:
            renewed.set()

    monkeypatch.setattr(runtime_heartbeat, "record_heartbeat", capture)
    loop = HeartbeatLoop(lambda: nullcontext(None), "long-cycle", "worker", 3, interval_seconds=0.01)
    loop.start()
    try:
        loop.update("busy", 3)
        assert renewed.wait(1)
        loop.update("error", 3, error_type="TestError", immediate=True)
    finally:
        assert loop.stop()
    assert len(calls) >= 2
    assert ("busy", None) in calls
    assert ("error", "TestError") in calls
