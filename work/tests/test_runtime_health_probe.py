from datetime import datetime, timedelta, timezone

import pytest

from app.services.runtime_heartbeat import record_heartbeat
from scripts.check_runtime_health import check


@pytest.mark.parametrize("configured,extra", [(False, []), (True, ["--instance-id", "other"])])
def test_cli_rejects_invalid_container_configuration_before_database(monkeypatch, capsys, configured, extra):
    from scripts import check_runtime_health as probe

    monkeypatch.setattr("sys.argv", ["probe", "--local-container", *extra])
    monkeypatch.setenv("FALCON_RUNTIME_CONTAINER_IDENTITY", "true" if configured else "false")

    def unexpected_database():
        pytest.fail("Invalid configuration must not open the database")

    monkeypatch.setattr(probe, "SessionLocal", unexpected_database)
    assert probe.main() == 2
    assert capsys.readouterr().out == "runtime health check failed (ValueError)\n"


def test_cli_checks_exact_local_container_role(monkeypatch, capsys, db_session):
    from contextlib import nullcontext

    from scripts import check_runtime_health as probe

    monkeypatch.setattr("sys.argv", ["probe", "--role", "worker", "--local-container"])
    monkeypatch.setenv("FALCON_RUNTIME_CONTAINER_IDENTITY", "true")
    monkeypatch.setattr(probe, "container_instance_id", lambda: "local-worker")
    monkeypatch.setattr(probe, "SessionLocal", lambda: nullcontext(db_session))
    record_heartbeat(db_session, "local-worker", "worker", "error", 1)
    record_heartbeat(db_session, "other-worker", "worker", "idle", 1)
    assert probe.main() == 1
    assert capsys.readouterr().out == "worker=error\n"


def test_cli_sanitizes_database_failure(monkeypatch, capsys):
    from scripts import check_runtime_health as probe

    monkeypatch.setattr("sys.argv", ["probe"])

    def unavailable_database():
        raise RuntimeError("sensitive connection details")

    monkeypatch.setattr(probe, "SessionLocal", unavailable_database)
    assert probe.main() == 2
    assert capsys.readouterr().out == "runtime health check failed (RuntimeError)\n"


def test_container_identity_matches_probe_and_is_opt_in(monkeypatch):
    from app.services import runtime_heartbeat

    monkeypatch.delenv("FALCON_RUNTIME_CONTAINER_IDENTITY", raising=False)
    assert runtime_heartbeat.new_instance_id() != runtime_heartbeat.new_instance_id()
    monkeypatch.setenv("FALCON_RUNTIME_CONTAINER_IDENTITY", "true")
    monkeypatch.setattr(runtime_heartbeat.socket, "gethostname", lambda: "worker-one")
    first = runtime_heartbeat.new_instance_id()
    assert first == runtime_heartbeat.container_instance_id()
    monkeypatch.setattr(runtime_heartbeat.socket, "gethostname", lambda: "worker-two")
    assert runtime_heartbeat.new_instance_id() != first


def test_probe_fails_closed_until_both_services_report_fresh(db_session):
    code, message = check(db_session)
    assert code == 1
    assert "worker=missing" in message and "scheduler=missing" in message
    record_heartbeat(db_session, "probe-worker", "worker", "idle", 1,
                     observed_at=datetime.now(timezone.utc))
    code, message = check(db_session, ("worker",))
    assert code == 0 and message == "worker=fresh"
    assert check(db_session)[0] == 1
    record_heartbeat(db_session, "probe-scheduler", "scheduler", "idle", 1,
                     observed_at=datetime.now(timezone.utc))
    assert check(db_session)[0] == 0


def test_role_probe_rejects_stale_and_failed_runtime(db_session):
    now = datetime.now(timezone.utc)
    record_heartbeat(db_session, "worker-probe", "worker", "idle", 1,
                     observed_at=now - timedelta(minutes=5))
    assert check(db_session, ("worker",)) == (1, "worker=stale")
    record_heartbeat(db_session, "worker-probe", "worker", "error", 2, observed_at=now)
    assert check(db_session, ("worker",)) == (1, "worker=error")
    record_heartbeat(db_session, "worker-probe", "worker", "busy", 3, observed_at=now)
    assert check(db_session, ("worker",)) == (0, "worker=fresh")


def test_role_probe_rejects_future_heartbeat_until_observed_time_catches_up(db_session):
    from app.services.runtime_heartbeat import runtime_status

    now = datetime.now(timezone.utc)
    future = now + timedelta(minutes=5)
    record_heartbeat(db_session, "clock-skewed-worker", "worker", "idle", 1,
                     observed_at=future)
    assert check(db_session, ("worker",)) == (1, "worker=unknown")
    report = runtime_status(db_session, now=future)
    assert report["roles"]["worker"]["status"] == "fresh"


def test_instance_probe_cannot_borrow_a_healthy_replica_or_another_role(db_session):
    now = datetime.now(timezone.utc)
    record_heartbeat(db_session, "failed-replica", "worker", "error", 1, observed_at=now)
    record_heartbeat(db_session, "healthy-replica", "worker", "idle", 2,
                     observed_at=now + timedelta(microseconds=1))
    assert check(db_session, ("worker",), instance_id="failed-replica") == (1, "worker=error")
    assert check(db_session, ("worker",), instance_id="healthy-replica") == (0, "worker=fresh")
    assert check(db_session, ("worker",), instance_id="missing-replica") == (1, "worker=missing")
    assert check(db_session, ("scheduler",), instance_id="healthy-replica") == (1, "scheduler=missing")
