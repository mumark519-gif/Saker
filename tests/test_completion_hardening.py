from datetime import datetime, timezone

from app.api.artifacts import user_root
from scripts.scheduler import next_run


def test_scheduler_calculates_next_run():
    now = datetime(2026, 8, 21, 12, 30, tzinfo=timezone.utc)
    assert next_run("0 13 * * *", now).hour == 13
    assert next_run("*/15 * * * *", now).minute == 45


def test_artifact_roots_are_tenant_isolated(tmp_path, monkeypatch):
    import app.services.artifact_storage as artifacts
    monkeypatch.setattr(artifacts, "generated_root", lambda: tmp_path)
    a = user_root("alice")
    b = user_root("bob")
    assert a != b
    assert a.parent == tmp_path
    assert b.parent == tmp_path
