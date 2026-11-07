"""General Work Decisions must expire before grant and action admission."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from billing_support import paid_auth as _auth
from test_work_core import _approval_plan
from test_work_pause_recovery import _create

from app.models import WorkApproval
from app.services import work_core


def _waiting(client, monkeypatch):
    job, headers = _create(client, monkeypatch, _approval_plan)
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    return job, headers, waiting["steps"][0], waiting["approvals"][0]


@pytest.mark.parametrize("timestamp", ["boundary", "missing", "future"])
def test_expired_or_invalid_decision_cannot_be_granted(client, monkeypatch, db_session, timestamp):
    job, headers, step, approval = _waiting(client, monkeypatch)
    observed = work_core.now()
    row = db_session.get(WorkApproval, approval["id"])
    row.requested_at = {"boundary": observed - timedelta(minutes=30), "missing": None,
                        "future": observed + timedelta(minutes=1)}[timestamp]
    db_session.commit()
    monkeypatch.setattr(work_core, "now", lambda: observed)
    response = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve",
                           headers=headers, json={"scope_hash": approval["scope_hash"]})
    assert response.status_code == 409
    assert "expired" in response.text.lower()
    current = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert current["status"] == "waiting_approval"
    assert current["approvals"][0]["status"] == "expired"
    assert current["steps"][0]["attempts"] == 0
    refreshed = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/refresh-decision",
                            headers=headers, json={"scope_hash": approval["scope_hash"]})
    assert refreshed.status_code == 200, refreshed.text
    review = refreshed.json()
    assert review["status"] == "waiting_approval"
    fresh = next(item for item in review["approvals"] if item["status"] == "pending")
    assert review["approvals"][-1]["id"] == fresh["id"]
    assert fresh["id"] != approval["id"] and fresh["scope_hash"] != approval["scope_hash"]
    assert fresh["expires_at"] is not None
    assert review["steps"][0]["attempts"] == 0
    replay = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve",
                        headers=headers, json={"scope_hash": approval["scope_hash"]})
    assert replay.status_code == 409
    granted = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve",
                          headers=headers, json={"scope_hash": fresh["scope_hash"]})
    assert granted.status_code == 200, granted.text


@pytest.mark.parametrize("expire_at_admission", ["queued", "budget", "started"])
def test_granted_decision_expiring_before_action_requires_new_review(
    client, monkeypatch, db_session, expire_at_admission,
):
    job, headers, step, approval = _waiting(client, monkeypatch)
    assert client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve",
                       headers=headers, json={"scope_hash": approval["scope_hash"]}).status_code == 200
    observed = work_core.now()
    if expire_at_admission == "budget":
        original = work_core._reserve_budget

        def reserve(*args, **kwargs):
            original(*args, **kwargs)
            monkeypatch.setattr(work_core, "decision_now", lambda: observed + timedelta(minutes=31))

        monkeypatch.setattr(work_core, "_reserve_budget", reserve)
    elif expire_at_admission == "started":
        original = work_core._event

        def event(db, job, event_type, *args, **kwargs):
            original(db, job, event_type, *args, **kwargs)
            if event_type == "STEP_STARTED":
                monkeypatch.setattr(work_core, "decision_now", lambda: observed + timedelta(minutes=31))

        monkeypatch.setattr(work_core, "_event", event)
    else:
        row = db_session.get(WorkApproval, approval["id"])
        row.requested_at = observed - timedelta(minutes=31)
        db_session.commit()
    calls = []
    monkeypatch.setattr(work_core, "_run_internal", lambda *args: calls.append(args))
    response = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "waiting_approval"
    assert calls == [] and result["steps"][0]["attempts"] == 0
    assert result["proof_available"] is False
    assert sorted(item["status"] for item in result["approvals"]) == ["expired", "pending"]


@pytest.mark.parametrize("invalid_review", ["fresh", "wrong_scope", "cancelled"])
def test_refresh_cannot_bypass_current_review_or_cancel(client, monkeypatch, invalid_review):
    job, headers, step, approval = _waiting(client, monkeypatch)
    if invalid_review == "cancelled":
        assert client.post(f"/work/jobs/{job['id']}/cancel", headers=headers).status_code == 200
    response = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/refresh-decision",
                           headers=headers, json={"scope_hash": "0" * 64 if invalid_review == "wrong_scope"
                                                  else approval["scope_hash"]})
    assert response.status_code == 409, response.text
    current = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert len(current["approvals"]) == 1
    assert current["steps"][0]["attempts"] == 0
    assert current["status"] == ("cancelled" if invalid_review == "cancelled" else "waiting_approval")


def test_refresh_is_owner_scoped(client, monkeypatch):
    job, headers, step, approval = _waiting(client, monkeypatch)
    _, stranger = _auth(client)
    endpoint = f"/work/jobs/{job['id']}/steps/{step['id']}/refresh-decision"
    for request_headers, expected in [(stranger, 404), ({}, 401)]:
        response = client.post(endpoint, headers=request_headers,
                               json={"scope_hash": approval["scope_hash"]})
        assert response.status_code == expected, response.text
    current = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert len(current["approvals"]) == 1 and current["steps"][0]["attempts"] == 0


def test_concurrent_refresh_creates_only_one_fresh_review(client, monkeypatch, db_session):
    from app.api import work as work_api

    job, headers, step, approval = _waiting(client, monkeypatch)
    row = db_session.get(WorkApproval, approval["id"])
    row.requested_at = work_core.now() - timedelta(minutes=31)
    db_session.commit()
    ready = Barrier(2)
    original = work_api.refresh_decision

    def synchronized(*args, **kwargs):
        ready.wait(timeout=15)
        return original(*args, **kwargs)

    monkeypatch.setattr(work_api, "refresh_decision", synchronized)
    endpoint = f"/work/jobs/{job['id']}/steps/{step['id']}/refresh-decision"
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(client.post, endpoint, headers=headers,
                                json={"scope_hash": approval["scope_hash"]}) for _ in range(2)]
        responses = [request.result(timeout=30) for request in requests]
    assert sorted(response.status_code for response in responses) == [200, 409]
    current = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert sorted(item["status"] for item in current["approvals"]) == ["expired", "pending"]
    assert current["status"] == "waiting_approval"
    assert current["steps"][0]["attempts"] == 0 and current["proof_available"] is False
