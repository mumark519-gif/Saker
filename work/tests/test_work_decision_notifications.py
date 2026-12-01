"""Decision notices record requests without granting execution authority."""
from datetime import timedelta

from billing_support import paid_auth as _auth
from test_work_core import _approval_plan, _project

from app.models import Notification, WorkApproval, WorkJob
from app.services import notification_service, work_core


def _waiting(client, monkeypatch, headers):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    hub = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": hub["id"], "goal": "Review private material before external action",
    })
    assert created.status_code == 201, created.text
    identity = created.json()["id"]
    waiting = client.post(f"/work/jobs/{identity}/run", headers=headers)
    assert waiting.status_code == 200, waiting.text
    assert waiting.json()["status"] == "waiting_approval"
    return waiting.json()


def test_pending_decision_notifies_once_without_approving_or_exposing_goal(client, monkeypatch, db_session):
    username, owner = _auth(client)
    waiting = _waiting(client, monkeypatch, owner)
    for _ in range(2):
        assert client.post(f"/work/jobs/{waiting['id']}/run", headers=owner).status_code == 409
    inbox = client.get("/notifications", headers=owner).json()
    assert inbox["unread_count"] == 1
    notice = inbox["notifications"][0]
    assert notice["kind"] == "decision_requested" and notice["work_job_id"] == waiting["id"]
    assert notice["mission_id"] is None
    assert "current status or expiry" in notice["message"] and "grants no permission" in notice["message"]
    assert "private material" not in str(inbox)
    approval = db_session.query(WorkApproval).filter_by(job_id=waiting["id"], username=username).one()
    assert approval.status == "pending"
    assert db_session.get(WorkJob, waiting["id"]).status == "waiting_approval"
    _, other = _auth(client)
    assert client.get("/notifications", headers=other).json()["notifications"] == []
    assert client.post(f"/notifications/{notice['id']}/read", headers=other).status_code == 404


def test_decision_opt_out_never_bypasses_the_required_review(client, monkeypatch):
    _, owner = _auth(client)
    assert client.put("/notifications/preferences", headers=owner, json={"work_enabled": False}).status_code == 200
    waiting = _waiting(client, monkeypatch, owner)
    assert waiting["approvals"][0]["status"] == "pending"
    assert client.get("/notifications", headers=owner).json()["notifications"] == []


def test_expired_review_creates_one_fresh_notice_without_reusing_old_authority(client, monkeypatch, db_session):
    username, owner = _auth(client)
    waiting = _waiting(client, monkeypatch, owner)
    step, approval = waiting["steps"][0], waiting["approvals"][0]
    old_notice = client.get("/notifications", headers=owner).json()["notifications"][0]
    assert client.post(f"/notifications/{old_notice['id']}/read", headers=owner).status_code == 200
    row = db_session.query(WorkApproval).filter_by(id=approval["id"]).one()
    expired_at = work_core.decision_deadline(row) + timedelta(seconds=1)
    monkeypatch.setattr(work_core, "decision_now", lambda: expired_at)
    path = f"/work/jobs/{waiting['id']}/steps/{step['id']}/refresh-decision"
    renewed = client.post(path, headers=owner, json={"scope_hash": approval["scope_hash"]})
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()["status"] == "waiting_approval"
    approvals = renewed.json()["approvals"]
    assert sorted(item["status"] for item in approvals) == ["expired", "pending"]
    fresh = next(item for item in approvals if item["status"] == "pending")
    assert fresh["scope_hash"] != approval["scope_hash"]
    duplicate = client.post(path, headers=owner, json={"scope_hash": fresh["scope_hash"]})
    assert duplicate.status_code == 409
    inbox = client.get("/notifications", headers=owner).json()
    assert len(inbox["notifications"]) == 2 and inbox["unread_count"] == 1
    assert len({item["id"] for item in inbox["notifications"]}) == 2
    assert all(item["work_job_id"] == waiting["id"] for item in inbox["notifications"])
    db_session.expire_all()
    assert db_session.query(WorkApproval).filter_by(job_id=waiting["id"], username=username, status="granted").count() == 0


def test_decision_notice_staging_rolls_back_and_rejects_foreign_or_cancelled_state(client, monkeypatch, db_session):
    username, owner = _auth(client)
    waiting = _waiting(client, monkeypatch, owner)
    db_session.query(Notification).filter_by(username=username).delete()
    db_session.commit()
    job = db_session.get(WorkJob, waiting["id"])
    approval = db_session.query(WorkApproval).filter_by(job_id=job.id).one()
    notification_service.decision_requested_notice(db_session, job, approval)
    notification_service.decision_requested_notice(db_session, job, approval)
    assert len([row for row in db_session.new if isinstance(row, Notification)]) == 1
    db_session.rollback()
    assert db_session.query(Notification).filter_by(username=username).count() == 0
    job.cancel_requested = 1
    notification_service.decision_requested_notice(db_session, job, approval)
    assert not any(isinstance(row, Notification) for row in db_session.new)
    job.cancel_requested = 0
    approval.username = "foreign-owner"
    notification_service.decision_requested_notice(db_session, job, approval)
    assert not any(isinstance(row, Notification) for row in db_session.new)
    db_session.rollback()
