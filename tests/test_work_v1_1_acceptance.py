"""Falcon Work V1.1 acceptance: approve/resume, AgentTask, multi-worker, provider honesty."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event
from time import sleep

import pytest
from billing_support import paid_auth as _auth
from test_work_core import _project

from app.intelligence.planning import ExecutionPlan, PlanStep
from app.models import WorkJob
from app.services import booking_provider, booking_work, work_core, work_runner
from app.services.chat_work import automatic_work_decision


BOOKING_GOAL = "Book a hotel in Istanbul tomorrow for 3 nights for 2 guests under $900"


@pytest.fixture
def mock_booking(monkeypatch):
    monkeypatch.setenv("FALCON_BOOKING_PROVIDER", "mock")
    monkeypatch.delenv("FALCON_BOOKING_FAIL_SEARCH", raising=False)
    monkeypatch.delenv("FALCON_BOOKING_FAIL_CONFIRM", raising=False)
    booking_provider.clear_mock_booking_confirmations()
    yield
    booking_provider.clear_mock_booking_confirmations()


def _booking_plan(goal, *_args, **_kwargs):
    understand = PlanStep(id="understand", action="Understand", kind="reasoning")
    search = PlanStep(
        id="search", action="Search hotels", kind="tool", tool="booking.search",
        depends_on=[understand.id],
        success_criteria=["provider readiness is explicit", "offers include prices"],
    )
    confirm = PlanStep(
        id="confirm", action="Confirm hotel reservation", kind="action", tool="booking.confirm",
        requires_approval=True, depends_on=[search.id],
        success_criteria=[
            "authorization covers hotel, dates, guests, total price, and cancellation terms",
            "confirmation id is provider-verified",
            "test adapters are never reported as live bookings",
        ],
    )
    verify = PlanStep(id="verify", action="Verify", kind="verification", depends_on=[confirm.id])
    finish = PlanStep(id="finish", action="Finish", kind="synthesis", depends_on=[verify.id])
    return ExecutionPlan(
        id="booking-plan", goal=goal,
        steps=[understand, search, confirm, verify, finish],
        success_criteria=["verified booking confirmation"],
    )


def _waiting_booking(client, monkeypatch, mock_booking):
    monkeypatch.setattr(work_core.planner, "create", _booking_plan)
    _, headers = _auth(client)
    project = _project(client, headers, "Booking V1.1")
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": BOOKING_GOAL,
    })
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["lifecycle"] == "queued"
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert waiting.status_code == 200, waiting.text
    body = waiting.json()
    assert body["status"] == "waiting_approval"
    assert body["lifecycle"] == "awaiting_approval"
    step = next(item for item in body["steps"] if item["status"] == "waiting_approval")
    assert step["capability"] == "booking.confirm"
    approval = next(
        item for item in body["approvals"]
        if item["step_id"] == step["id"] and item["status"] == "pending"
    )
    return body, headers, step, approval


def _exact_approve(client, headers, job_id, step_id, scope_hash):
    return client.post(
        f"/work/jobs/{job_id}/steps/{step_id}/approve",
        headers=headers,
        json={"scope_hash": scope_hash, "confirmation_scope_hash": scope_hash},
    )


def test_1_approval_then_successful_resume(client, monkeypatch, mock_booking):
    waiting, headers, step, approval = _waiting_booking(client, monkeypatch, mock_booking)
    granted = _exact_approve(client, headers, waiting["id"], step["id"], approval["scope_hash"])
    assert granted.status_code == 200, granted.text
    assert granted.json()["status"] == "granted"
    resumed = client.post(f"/work/jobs/{waiting['id']}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    result = resumed.json()
    assert result["status"] == "completed"
    assert result["lifecycle"] == "completed"
    assert result["proof_available"] is True
    confirm = next(item for item in result["steps"] if item["capability"] == "booking.confirm")
    assert confirm["status"] == "completed"
    assert confirm["result"]["source"] == "test_adapter"
    assert confirm["result"]["live"] is False
    assert confirm["result"]["confirmation_id"].startswith("TEST-")
    assert any(item.get("kind") == "booking_confirmation" for item in result["artifacts"])


def test_2_rejected_approval_prevents_execution(client, monkeypatch, mock_booking):
    waiting, headers, step, approval = _waiting_booking(client, monkeypatch, mock_booking)
    denied = client.post(
        f"/work/jobs/{waiting['id']}/steps/{step['id']}/reject",
        headers=headers,
        json={"scope_hash": approval["scope_hash"]},
    )
    assert denied.status_code == 200, denied.text
    assert denied.json()["status"] == "denied"
    detail = client.get(f"/work/jobs/{waiting['id']}", headers=headers).json()
    assert detail["status"] == "cancelled"
    assert detail["lifecycle"] == "cancelled"
    confirm = next(item for item in detail["steps"] if item["capability"] == "booking.confirm")
    assert confirm["status"] == "cancelled"
    assert confirm.get("result") in (None, {})
    resumed = client.post(f"/work/jobs/{waiting['id']}/resume", headers=headers)
    assert resumed.status_code == 409


def test_3_cancelled_jobs_cannot_continue(client, monkeypatch, mock_booking):
    waiting, headers, step, approval = _waiting_booking(client, monkeypatch, mock_booking)
    cancelled = client.post(f"/work/jobs/{waiting['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["lifecycle"] == "cancelled"
    late = _exact_approve(client, headers, waiting["id"], step["id"], approval["scope_hash"])
    assert late.status_code == 409
    resumed = client.post(f"/work/jobs/{waiting['id']}/resume", headers=headers)
    assert resumed.status_code == 409
    detail = client.get(f"/work/jobs/{waiting['id']}", headers=headers).json()
    assert detail["status"] == "cancelled"
    assert detail["lifecycle"] == "cancelled"


def test_4_duplicate_approval_cannot_duplicate_booking(client, monkeypatch, mock_booking):
    waiting, headers, step, approval = _waiting_booking(client, monkeypatch, mock_booking)
    first = _exact_approve(client, headers, waiting["id"], step["id"], approval["scope_hash"])
    assert first.status_code == 200, first.text
    duplicate = _exact_approve(client, headers, waiting["id"], step["id"], approval["scope_hash"])
    assert duplicate.status_code == 409
    resumed = client.post(f"/work/jobs/{waiting['id']}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "completed"
    confirmation_id = next(
        item["result"]["confirmation_id"]
        for item in resumed.json()["steps"]
        if item["capability"] == "booking.confirm"
    )
    # Second resume must not create another confirmation for the completed step.
    again = client.post(f"/work/jobs/{waiting['id']}/resume", headers=headers)
    assert again.status_code == 409
    assert len(booking_provider._MOCK_CONFIRMATIONS) == 1
    assert next(iter(booking_provider._MOCK_CONFIRMATIONS.values())).confirmation_id == confirmation_id


def test_5_worker_restart_restores_pending_booking(client, monkeypatch, mock_booking, db_session):
    waiting, headers, step, approval = _waiting_booking(client, monkeypatch, mock_booking)
    assert _exact_approve(client, headers, waiting["id"], step["id"], approval["scope_hash"]).status_code == 200
    job = db_session.get(WorkJob, waiting["id"])
    assert job is not None and job.status == "pending"
    token = work_runner.claim(db_session, job, states={"pending"})
    job.status = "running"
    job.runner_lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=2)
    db_session.commit()
    # Crashed worker still holds the expired token; recovery must reclaim and finish.
    recovered = work_core.process_next_work_run(db_session)
    assert recovered is not None and recovered.id == waiting["id"]
    assert recovered.status == "completed"
    assert recovered.proof_json
    detail = client.get(f"/work/jobs/{waiting['id']}", headers=headers).json()
    assert detail["lifecycle"] == "completed"
    assert work_runner.is_active(db_session.get(WorkJob, waiting["id"])) is False
    del token  # silence unused; claim was for crash simulation


def test_6_two_workers_cannot_confirm_simultaneously(client, monkeypatch, mock_booking, db_session):
    waiting, headers, step, approval = _waiting_booking(client, monkeypatch, mock_booking)
    assert _exact_approve(client, headers, waiting["id"], step["id"], approval["scope_hash"]).status_code == 200
    entered, release = Event(), Event()
    calls: list[str] = []
    original = booking_work.confirm_selected_offer

    def slow_confirm(*args, **kwargs):
        calls.append("confirm")
        entered.set()
        assert release.wait(10), "peer worker did not observe the active lease"
        return original(*args, **kwargs)

    monkeypatch.setattr(booking_work, "confirm_selected_offer", slow_confirm)

    def resume():
        return client.post(f"/work/jobs/{waiting['id']}/resume", headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(resume)
        assert entered.wait(10), "first worker never reached booking confirm"
        second = pool.submit(resume)
        sleep(0.2)
        release.set()
        statuses = sorted(future.result().status_code for future in (first, second))
    assert statuses == [200, 409]
    assert calls == ["confirm"]
    detail = client.get(f"/work/jobs/{waiting['id']}", headers=headers).json()
    assert detail["status"] == "completed"
    assert detail["lifecycle"] == "completed"
    assert len(booking_provider._MOCK_CONFIRMATIONS) == 1


def test_7_agent_task_uses_canonical_lifecycle(client, mock_booking):
    _, headers = _auth(client)
    project = _project(client, headers, "AgentTask Work hub")
    created = client.post("/tasks", headers=headers, json={
        "project_id": project["id"],
        "goal": "Prepare a short project briefing without booking.",
        "approval_required": False,
    })
    assert created.status_code == 200, created.text
    task = created.json()
    assert task["work_job_id"] == task["id"]
    assert task["execution_engine"] == "work"
    assert task["lifecycle"] in {"queued", "awaiting_approval", "running", "completed"}
    assert "lifecycle_states" in task
    detail = client.get(f"/tasks/{task['id']}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["work_job_id"] == task["id"]
    assert body["execution_engine"] == "work"
    assert body["work_url"].endswith(f"/work/jobs/{task['id']}")
    work = client.get(f"/work/jobs/{task['id']}", headers=headers)
    assert work.status_code == 200
    assert work.json()["id"] == task["id"]
    assert work.json()["lifecycle"] in body["lifecycle_states"]


def test_8_provider_failure_produces_recoverable_blocked_state(client, monkeypatch, mock_booking):
    waiting, headers, step, approval = _waiting_booking(client, monkeypatch, mock_booking)
    assert _exact_approve(client, headers, waiting["id"], step["id"], approval["scope_hash"]).status_code == 200
    monkeypatch.setenv("FALCON_BOOKING_FAIL_CONFIRM", "1")
    resumed = client.post(f"/work/jobs/{waiting['id']}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    body = resumed.json()
    assert body["status"] == "blocked"
    assert body["lifecycle"] == "failed"
    assert "confirmation failed" in (body["error"] or "").lower() or "test adapter" in (body["error"] or "").lower()
    confirm = next(item for item in body["steps"] if item["capability"] == "booking.confirm")
    assert confirm["status"] == "blocked"
    assert len(booking_provider._MOCK_CONFIRMATIONS) == 0
    events = [item["type"] for item in body.get("events") or []]
    assert "PROVIDER_BLOCKED" in events


def test_9_chat_to_work_booking_admission_intact(mock_booking):
    missing = automatic_work_decision("Book a hotel for me")
    assert missing["reason"] == "missing_information"
    decision = automatic_work_decision(BOOKING_GOAL)
    assert decision["route"] == "work"
    assert decision["requires_approval"] is True
    readiness = booking_work.provider_readiness()
    assert readiness["implementation_status"] == "test_adapter"
    licensed = booking_provider.LicensedBookingAdapter().readiness()
    assert licensed["can_search"] is False
    assert licensed["can_book"] is False
    assert "FALCON_BOOKING_API_KEY" in licensed["required_credentials"]
    assert licensed["required_agreements"]


def test_10_api_exposes_lifecycle_states_for_frontend(client, monkeypatch, mock_booking):
    waiting, headers, step, approval = _waiting_booking(client, monkeypatch, mock_booking)
    assert waiting["lifecycle"] == "awaiting_approval"
    assert "awaiting_approval" in waiting["lifecycle_states"]
    assert "completed" in waiting["lifecycle_states"]
    assert "cancelled" in waiting["lifecycle_states"]
    assert _exact_approve(client, headers, waiting["id"], step["id"], approval["scope_hash"]).status_code == 200
    completed = client.post(f"/work/jobs/{waiting['id']}/resume", headers=headers).json()
    assert completed["lifecycle"] == "completed"
    cancelled_job = client.post("/work/jobs", headers=headers, json={
        "project_id": waiting["project_id"], "goal": BOOKING_GOAL,
    }).json()
    stopped = client.post(f"/work/jobs/{cancelled_job['id']}/cancel", headers=headers).json()
    assert stopped["lifecycle"] == "cancelled"
