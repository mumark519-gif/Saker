"""Falcon Work V1 acceptance scenarios A–H (controlled adapters + durable core)."""
from __future__ import annotations

import pytest
from test_finance_api import _auth

from app.intelligence.classification import classify_task
from app.intelligence.planning import planner
from app.services import booking_provider, booking_work, work_lifecycle
from app.services.capability_selection import select_capabilities
from app.services.chat_work import automatic_work_decision


BOOKING_GOAL = (
    "Book a hotel in Istanbul tomorrow for 3 nights for 2 guests under $900"
)


def _project(client, headers, name="Work V1 project"):
    from billing_support import grant_paid_code

    grant_paid_code(client, headers)
    response = client.post("/projects", headers=headers, json={"name": name, "description": ""})
    assert response.status_code in {200, 201}, response.text
    return response.json()


@pytest.fixture
def mock_booking(monkeypatch):
    monkeypatch.setenv("FALCON_BOOKING_PROVIDER", "mock")
    monkeypatch.delenv("FALCON_BOOKING_FAIL_SEARCH", raising=False)
    monkeypatch.delenv("FALCON_BOOKING_FAIL_CONFIRM", raising=False)
    yield


def test_a_research_plan_selects_research_capabilities_and_report_artifact():
    goal = "Research and compare five grid-storage companies and produce a cited report"
    analysis = classify_task(goal)
    selected = select_capabilities(
        goal,
        analysis,
        enabled_skills=[{
            "id": "deep-research", "name": "Deep Research",
            "description": "cited reports", "category": "research",
        }],
        connected_connectors=[],
    )
    plan = planner.create(goal, analysis, require_verification=True, required_artifacts=["report"])
    assert analysis.domain.value == "research" or "research" in selected["selected_agents"]
    assert "deep-research" in selected["selected_skills"]
    assert any(step.kind == "artifact" and step.artifact_kind == "report" for step in plan.steps)
    assert any(step.kind == "verification" for step in plan.steps)


def test_b_file_analysis_plan_uses_documents_and_report():
    goal = "Analyze the uploaded quarterly PDFs and create a consolidated report"
    analysis = classify_task(goal)
    plan = planner.create(goal, analysis, require_verification=True, required_artifacts=["report"])
    assert any(step.kind == "artifact" for step in plan.steps)
    assert any(step.kind == "verification" for step in plan.steps)


def test_c_multi_agent_research_then_presentation_plan():
    goal = "Research renewable energy policy and create a presentation"
    analysis = classify_task(goal)
    plan = planner.create(goal, analysis, require_verification=True, required_artifacts=["presentation"])
    kinds = [step.kind for step in plan.steps]
    assert any(step.kind == "artifact" and step.artifact_kind == "presentation" for step in plan.steps)
    assert "verification" in kinds
    assert "synthesis" in kinds


def test_d_hotel_booking_missing_info_and_provider_gate(mock_booking):
    assert automatic_work_decision("Book a hotel for me")["reason"] == "missing_information"
    decision = automatic_work_decision(BOOKING_GOAL)
    assert decision["route"] == "work"
    assert decision["requires_approval"] is True
    readiness = booking_work.provider_readiness()
    assert readiness["implementation_status"] == "test_adapter"
    assert readiness["can_search"] is True
    inventory = booking_work.search_inventory(BOOKING_GOAL)
    assert inventory["offers"]
    assert all(offer["source"] == "test_adapter" for offer in inventory["offers"])
    with pytest.raises(booking_provider.BookingProviderError):
        booking_provider.UnavailableBookingProvider().search(
            booking_work.parse_booking_request(BOOKING_GOAL)
        )


def test_d_hotel_plan_and_confirm_never_claims_live(client, mock_booking):
    analysis = classify_task(BOOKING_GOAL)
    plan = planner.create(BOOKING_GOAL, analysis, require_verification=True)
    assert any(step.tool == "booking.search" for step in plan.steps)
    assert any(step.kind == "action" and step.tool == "booking.confirm" and step.requires_approval for step in plan.steps)

    _, headers = _auth(client)
    project = _project(client, headers, "Booking hub")
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": BOOKING_GOAL,
    })
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["lifecycle"] == "queued"
    assert any(step.get("capability") == "booking.search" for step in job["steps"])

    inventory = booking_work.search_inventory(BOOKING_GOAL)
    offer = booking_work.select_offer(inventory)
    confirmation = booking_work.confirm_selected_offer(
        inventory, offer, authorization_id="approval-fixture",
    )
    assert confirmation["source"] == "test_adapter"
    assert confirmation["live"] is False
    assert confirmation["confirmation_id"].startswith("TEST-")


def test_e_recovery_after_provider_failure(mock_booking, monkeypatch):
    monkeypatch.setenv("FALCON_BOOKING_FAIL_SEARCH", "1")
    with pytest.raises(booking_provider.BookingProviderError):
        booking_work.search_inventory(BOOKING_GOAL)
    monkeypatch.delenv("FALCON_BOOKING_FAIL_SEARCH")
    inventory = booking_work.search_inventory(BOOKING_GOAL)
    assert inventory["offers"]


def test_f_lifecycle_and_persistence_mapping(client):
    assert work_lifecycle.public_lifecycle("pending") == "queued"
    assert work_lifecycle.public_lifecycle("waiting_approval") == "awaiting_approval"
    assert work_lifecycle.public_lifecycle("paused") == "paused"
    assert work_lifecycle.public_lifecycle("completed", proof_available=False) == "partially_completed"
    assert work_lifecycle.public_lifecycle("blocked", has_partial_artifacts=True) == "partially_completed"
    assert work_lifecycle.public_lifecycle("running", pause_requested=True, worker_active=False) == "recovering"
    _, headers = _auth(client)
    project = _project(client, headers, "Lifecycle hub")
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"],
        "goal": "Prepare a short project briefing.",
    })
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["lifecycle"] == "queued"
    assert "awaiting_approval" in job["lifecycle_states"]
    detail = client.get(f"/work/jobs/{job['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["id"] == job["id"]
    assert detail.json()["lifecycle"] == "queued"


def test_g_permissions_block_booking_without_authorization(mock_booking):
    inventory = booking_work.search_inventory(BOOKING_GOAL)
    offer = booking_work.select_offer(inventory)
    with pytest.raises(booking_provider.BookingProviderError):
        booking_work.confirm_selected_offer(inventory, offer, authorization_id="   ")
    confirmation = booking_work.confirm_selected_offer(
        inventory, offer, authorization_id="decision-test",
    )
    assert confirmation["live"] is False


def test_h_cancel_propagates_on_durable_job(client):
    _, headers = _auth(client)
    project = _project(client, headers, "Cancel hub")
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"],
        "goal": "Research renewable energy storage and produce a report",
    })
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]
    cancelled = client.post(f"/work/jobs/{job_id}/cancel", headers=headers)
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["status"] == "cancelled"
    assert body["lifecycle"] == "cancelled"
    resume = client.post(f"/work/jobs/{job_id}/resume", headers=headers)
    assert resume.status_code >= 400
