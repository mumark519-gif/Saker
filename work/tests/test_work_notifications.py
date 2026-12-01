"""Real API/persistence attention notices; no external notification delivery."""
from datetime import datetime, timedelta, timezone

from alembic import command
from alembic.config import Config
from billing_support import paid_auth as _auth
from sqlalchemy import create_engine, inspect
from test_work_core import _project

from app.models import AuditLogRecord, Notification, NotificationPreference
from app.services import notification_service, work_missions


def _mission(client, owner, **policy):
    project = _project(client, owner)
    response = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Attention needed", "objective": "Inspect owned data",
        "success_criteria": [{"type": "run_verified"}], **policy,
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_deadline_notice_is_persisted_once_owner_scoped_and_read_idempotently(client, monkeypatch, db_session):
    _, owner = _auth(client)
    deadline = datetime.now(timezone.utc) + timedelta(hours=1)
    mission = _mission(client, owner, deadline_at=deadline.isoformat())
    monkeypatch.setattr(work_missions, "_now", lambda: deadline)
    for key in ("first", "duplicate"):
        response = client.post(f"/work/missions/{mission['id']}/runs", headers=owner, json={"trigger_key": key})
        assert response.status_code == 409, response.text
    inbox = client.get("/notifications", headers=owner)
    assert inbox.status_code == 200, inbox.text
    page = inbox.json()
    assert page["unread_count"] == 1 and page["work_enabled"] is True
    notice = page["notifications"][0]
    assert notice["mission_id"] == mission["id"] and notice["kind"] == "mission_deadline"
    assert "no completion is claimed" in notice["message"] and "event_key" not in notice
    assert db_session.query(Notification).count() == 1
    _, other = _auth(client)
    assert client.get("/notifications", headers=other).json()["notifications"] == []
    path = f"/notifications/{notice['id']}/read"
    assert client.post(path, headers=other).status_code == 404
    first = client.post(path, headers=owner).json()
    assert first["read_at"] and client.post(path, headers=owner).json()["read_at"] == first["read_at"]
    assert client.get("/notifications", headers=owner).json()["unread_count"] == 0
    assert client.get("/notifications").status_code == 401


def test_browser_versioned_notification_routes_preserve_auth_and_ownership(client, monkeypatch):
    _, owner = _auth(client)
    deadline = datetime.now(timezone.utc) + timedelta(hours=1)
    mission = _mission(client, owner, deadline_at=deadline.isoformat())
    monkeypatch.setattr(work_missions, "_now", lambda: deadline)
    assert client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                       json={"trigger_key": "browser-route"}).status_code == 409
    for prefix in ("/v1", "/api/v1"):
        assert client.get(f"{prefix}/notifications").status_code == 401
        response = client.get(f"{prefix}/notifications", headers=owner)
        assert response.status_code == 200, response.text
        assert response.json()["unread_count"] == 1
    identity = response.json()["notifications"][0]["id"]
    _, other = _auth(client)
    assert client.get("/api/v1/notifications", headers=other).json()["notifications"] == []
    assert client.post(f"/api/v1/notifications/{identity}/read", headers=other).status_code == 404
    assert client.post(f"/api/v1/notifications/{identity}/read", headers=owner).status_code == 200
    assert client.get("/api/v1/notifications", headers=owner).json()["unread_count"] == 0
    assert client.put("/api/v1/notifications/preferences", headers=owner,
                      json={"work_enabled": False}).json() == {"work_enabled": False}
    assert client.get("/api/v1/notifications", headers=owner).json()["work_enabled"] is False


def test_opt_out_is_persistent_audited_and_fresh_for_cached_worker_session(client, monkeypatch, db_session):
    username, owner = _auth(client)
    assert client.put("/notifications/preferences", headers=owner, json={"work_enabled": True}).status_code == 200
    cached = db_session.get(NotificationPreference, username)
    assert cached.work_enabled == 1
    assert client.put("/notifications/preferences", headers=owner, json={"work_enabled": False}).json() == {"work_enabled": False}
    assert notification_service.work_enabled(db_session, username) is False
    deadline = datetime.now(timezone.utc) + timedelta(hours=1)
    mission = _mission(client, owner, deadline_at=deadline.isoformat())
    monkeypatch.setattr(work_missions, "_now", lambda: deadline)
    assert client.post(f"/work/missions/{mission['id']}/runs", headers=owner, json={"trigger_key": "expired"}).status_code == 409
    assert client.get("/notifications", headers=owner).json()["notifications"] == []
    assert client.get(f"/work/missions/{mission['id']}", headers=owner).json()["status"] == "paused"
    assert db_session.query(AuditLogRecord).filter_by(username=username, event="notifications.work_preference_changed").count() == 2
    assert client.put("/notifications/preferences", headers=owner, json={"work_enabled": "false"}).status_code == 422


def test_only_exhausted_dispatch_emits_a_generic_deduplicated_notice(client, db_session):
    username, owner = _auth(client)
    mission = _mission(client, owner, schedule_cron="* * * * *", max_scheduled_runs=2)
    due = datetime.fromisoformat(mission["next_run_at"])
    if due.tzinfo is None:
        due = due.replace(tzinfo=timezone.utc)
    key = "schedule:" + due.isoformat()
    for seconds in (0, 60):
        work_missions.record_schedule_error(db_session, username, mission["id"], due, key, due + timedelta(seconds=seconds))
        assert client.get("/notifications", headers=owner).json()["unread_count"] == 0
    for seconds in (180, 300):
        work_missions.record_schedule_error(db_session, username, mission["id"], due, key, due + timedelta(seconds=seconds))
    page = client.get("/notifications", headers=owner).json()
    assert page["unread_count"] == 1 and page["notifications"][0]["kind"] == "mission_dispatch_exhausted"
    assert "no new Run" in page["notifications"][0]["message"]


def test_notification_page_is_bounded_and_disabling_retains_history(client, db_session):
    username, owner = _auth(client)
    mission = _mission(client, owner)
    locked = work_missions.owned_mission(db_session, username, mission["id"], lock=True)
    for index in range(30):
        notification_service.mission_notice(db_session, locked, "mission_dispatch_exhausted", f"fixture-{index}")
    db_session.commit()
    first = client.get("/notifications?limit=25", headers=owner).json()
    second = client.get("/notifications?offset=25&limit=25", headers=owner).json()
    assert len(first["notifications"]) == 25 and first["has_more"] is True and first["unread_count"] == 30
    assert len(second["notifications"]) == 5 and second["has_more"] is False
    assert not ({row["id"] for row in first["notifications"]} & {row["id"] for row in second["notifications"]})
    client.put("/notifications/preferences", headers=owner, json={"work_enabled": False})
    assert client.get("/notifications", headers=owner).json()["unread_count"] == 30
    assert client.get("/notifications?limit=101", headers=owner).status_code == 422
    assert client.get("/notifications?offset=10001", headers=owner).status_code == 422
    assert client.get("/notifications?offset=-1", headers=owner).status_code == 422
    assert client.get("/notifications?offset=10000", headers=owner).json()["notifications"] == []


def test_notification_migration_round_trip(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'notifications.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        assert {"notifications", "notification_preferences"} <= set(inspect(engine).get_table_names())
        assert "uq_notification_owner_event" in {row["name"] for row in inspect(engine).get_unique_constraints("notifications")}
        command.downgrade(config, "0039_conversation_context")
        assert "notifications" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        assert "notifications" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
