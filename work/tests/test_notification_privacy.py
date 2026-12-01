"""Notifications participate in the canonical account portability/erasure path."""
from datetime import datetime, timedelta, timezone

from test_account_security import _register_and_login
from test_work_notifications import _mission

from app.models import AuditLogRecord, Notification, NotificationPreference, Organization, Subscription, User
from app.services import work_missions


def _account_notice(client, monkeypatch, username):
    password, token = _register_and_login(client, username)
    headers = {"Authorization": f"Bearer {token}"}
    deadline = datetime.now(timezone.utc) + timedelta(hours=1)
    mission = _mission(client, headers, deadline_at=deadline.isoformat())
    with monkeypatch.context() as clock:
        clock.setattr(work_missions, "_now", lambda: deadline)
        expired = client.post(f"/work/missions/{mission['id']}/runs", headers=headers,
                              json={"trigger_key": "privacy-expiry"})
    assert expired.status_code == 409, expired.text
    assert client.put("/notifications/preferences", headers=headers,
                      json={"work_enabled": False}).status_code == 200
    notice = client.get("/notifications", headers=headers).json()["notifications"][0]
    return password, headers, notice


def test_notification_export_is_owned_complete_and_read_state_is_portable(client, monkeypatch):
    _, owner, notice = _account_notice(client, monkeypatch, "notice-export-owner")
    _, other, other_notice = _account_notice(client, monkeypatch, "notice-export-other")
    read = client.post(f"/notifications/{notice['id']}/read", headers=owner)
    assert read.status_code == 200
    exported = client.get("/account/data-export", headers=owner)
    assert exported.status_code == 200, exported.text
    records = exported.json()["records"]
    assert len(records["notifications"]) == 1
    saved = records["notifications"][0]
    assert saved["id"] == notice["id"] and saved["read_at"] == read.json()["read_at"]
    assert saved["mission_id"] == notice["mission_id"] and saved["message"] == notice["message"]
    assert records["notification_preferences"][0]["work_enabled"] == 0
    assert other_notice["id"] not in exported.text
    assert "notice-export-other" not in exported.text
    assert client.get("/notifications", headers=other).json()["unread_count"] == 1
    assert client.get("/account/data-export").status_code == 401


def test_confirmed_account_erasure_removes_notifications_but_preserves_other_owner(client, monkeypatch, db_session):
    password, owner, notice = _account_notice(client, monkeypatch, "notice-delete-owner")
    _, other, other_notice = _account_notice(client, monkeypatch, "notice-delete-other")
    rejected = client.request("DELETE", "/account", headers=owner,
                              json={"current_password": password, "confirmation": "DELETE"})
    assert rejected.status_code == 400
    assert client.get("/notifications", headers=owner).json()["notifications"][0]["id"] == notice["id"]
    paid = client.request("DELETE", "/account", headers=owner,
                          json={"current_password": password, "confirmation": "notice-delete-owner"})
    assert paid.status_code == 409
    organization = db_session.query(Organization).filter_by(owner_username="notice-delete-owner").one()
    subscription = db_session.query(Subscription).filter_by(organization_id=organization.id).one()
    subscription.status = "canceled"
    db_session.commit()
    deleted = client.request("DELETE", "/account", headers=owner,
                             json={"current_password": password, "confirmation": "notice-delete-owner"})
    assert deleted.status_code == 200, deleted.text
    db_session.expire_all()
    assert db_session.query(Notification).filter_by(username="notice-delete-owner").count() == 0
    assert db_session.query(NotificationPreference).filter_by(username="notice-delete-owner").count() == 0
    assert db_session.query(User).filter_by(username="notice-delete-owner").count() == 0
    assert db_session.query(AuditLogRecord).filter_by(username="notice-delete-owner").count() == 0
    audit = db_session.query(AuditLogRecord).filter_by(event="notifications.work_preference_changed", username=None).one()
    assert audit.details == {"account_deleted": True}
    assert client.get("/notifications", headers=owner).status_code == 401
    survivor = client.get("/notifications", headers=other).json()
    assert survivor["notifications"][0]["id"] == other_notice["id"]
    assert survivor["work_enabled"] is False and survivor["unread_count"] == 1
