"""Durable research must dispatch through Work, not run provider I/O in HTTP."""

from datetime import datetime, timedelta, timezone

from billing_support import paid_auth as _auth
from test_work_core import _project

from app.models import Project, WorkJob
from app.services.work_core import cancel_job, run_job
from app.services.work_v1_budget import validated_budget


def _queued(client, headers):
    hub = _project(client, headers)
    response = client.post("/research/runs", headers=headers, json={
        "query": "Research sourced company risks", "mode": "quick", "project_id": hub["id"],
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_mission_report_criterion_requires_owned_observed_saved_version(client, db_session, monkeypatch):
    from copy import deepcopy

    from app.models import EditableArtifact, EditableArtifactVersion
    from app.services import work_missions

    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: {"results": [{
        "url": "https://example.gov/evidence", "content": "Measured primary source evidence.",
    }]})
    owner, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    assert job.status == "completed"
    mission_id = client.post("/work/missions", headers=headers, json={
        "project_id": job.project_id, "title": "Report evidence", "objective": "Prepare a sourced report",
        "success_criteria": [{"type": "deliverable_kind", "kind": "report"}],
    }).json()["id"]
    mission = work_missions.owned_mission(db_session, owner, mission_id)
    assert work_missions.evaluate_run(db_session, mission, job)["status"] == "met"
    artifact_id = job.artifacts_json[0]["id"]
    artifact = db_session.get(EditableArtifact, artifact_id)
    snapshot = db_session.query(EditableArtifactVersion).filter_by(artifact_id=artifact_id, version=1).one()
    original = deepcopy(job.proof_json)
    damaged = deepcopy(original)
    damaged["deliverables"][0]["id"] = "unobserved-report"
    job.proof_json = damaged
    db_session.commit()
    assert work_missions.evaluate_run(db_session, mission, job)["status"] == "unmet"
    job.proof_json = original
    artifact.username = "another-owner"
    db_session.commit()
    assert work_missions.evaluate_run(db_session, mission, job)["status"] == "unmet"
    artifact.username = owner
    content = snapshot.content
    snapshot.content = "Changed saved evidence"
    db_session.commit()
    assert work_missions.evaluate_run(db_session, mission, job)["status"] == "unmet"
    snapshot.content = content
    db_session.commit()
    edited = client.put(f"/artifacts/editable/{artifact_id}", headers=headers, json={
        "title": artifact.title, "content": content + "\nAnalyst edit.",
        "project_id": artifact.project_id, "expected_version": 1,
    })
    assert edited.status_code == 200
    assert work_missions.evaluate_run(db_session, mission, job)["status"] == "met"
    duplicate = client.put(f"/artifacts/editable/{artifact_id}", headers=headers, json={
        "title": artifact.title, "content": content,
        "project_id": artifact.project_id, "expected_version": 2,
    })
    assert duplicate.status_code == 200
    original_attached = deepcopy(job.artifacts_json)
    relabelled_proof = deepcopy(original)
    relabelled_proof["deliverables"][0]["version"] = 3
    relabelled_attached = deepcopy(original_attached)
    relabelled_attached[0]["version"] = 3
    job.proof_json, job.artifacts_json = relabelled_proof, relabelled_attached
    db_session.commit()
    assert work_missions.evaluate_run(db_session, mission, job)["status"] == "unmet"
    job.proof_json, job.artifacts_json = original, original_attached
    db_session.commit()
    assert work_missions.evaluate_run(db_session, mission, job)["status"] == "met"


def test_worker_report_projects_persisted_evidence_and_run_identity(client, db_session, monkeypatch):
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: {"results": [{
        "url": "https://example.gov/evidence", "title": "Primary evidence",
        "content": "Measured adoption reached 42% in the measured sample.", "score": 0.75,
    }]})
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["work_job_id"])
    run_job(db_session, job)
    assert job.status == "completed", job.error
    assert job.proof_json and job.verification_json
    saved = client.get(f"/research/runs/{created['id']}", headers=headers).json()
    assert saved["status"] == "completed" and saved["progress"] == 100
    assert saved["proof_available"] is True
    assert len(saved["steps"]) == 5
    assert all(step["status"] == "completed" and step["attempts"] >= 1 for step in saved["steps"])
    assert all(step["started_at"] and step["completed_at"] for step in saved["steps"])
    assert saved["steps"][0]["kind"] == "tool"
    assert saved["budget"]["max_tool_calls"] == job.budget_json["max_tool_calls"]
    assert saved["consumed"]["tool_calls"] == job.consumed_json["tool_calls"]
    assert saved["work_job_id"] == job.id
    assert saved["citations"] == ["https://example.gov/evidence"]
    assert saved["evidence"][0]["excerpt"].startswith("Measured adoption")
    download = client.get(f"/research/runs/{created['id']}/report.md", headers=headers)
    assert download.status_code == 200
    assert download.text == saved["report_markdown"]
    listed = client.get("/research/runs", headers=headers).json()["runs"]
    assert listed[0]["status"] == "completed"
    assert len(saved["deliverables"]) == 1
    artifact = saved["deliverables"][0]
    assert artifact["source_run_id"] == job.id
    assert artifact["id"] in {item["id"] for item in job.proof_json["deliverables"]}
    opened = client.get(f"/artifacts/editable/{artifact['id']}", headers=headers).json()
    assert opened["content"] == saved["report_markdown"] and opened["current_version"] == 1
    edited = client.put(f"/artifacts/editable/{artifact['id']}", headers=headers, json={
        "title": opened["title"], "content": opened["content"] + "\n\nAnalyst note.",
        "project_id": opened["project_id"], "expected_version": 1,
    })
    assert edited.status_code == 200 and edited.json()["current_version"] == 2
    versions = client.get(f"/artifacts/editable/{artifact['id']}/versions", headers=headers).json()["versions"]
    assert versions[-1]["content"] == saved["report_markdown"]
    assert "Analyst note." not in saved["report_markdown"]
    for format in ["md", "html", "docx"]:
        exported = client.get(f"/artifacts/editable/{artifact['id']}/export/{format}", headers=headers)
        assert exported.status_code == 200 and exported.content
    _, other = _auth(client)
    assert client.get(f"/artifacts/editable/{artifact['id']}", headers=other).status_code == 404


def test_cancelled_research_never_calls_provider(client, db_session, monkeypatch):
    calls = []
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: calls.append(query))
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    cancel_job(db_session, job)
    assert client.get(f"/research/runs/{job.id}", headers=headers).json()["status"] == "cancelled"
    assert calls == [] and not job.proof_json
    assert client.get(f"/research/runs/{job.id}/report.md", headers=headers).status_code == 409


def test_deleting_queued_research_cancels_work(client, db_session, monkeypatch):
    calls = []
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: calls.append(query))
    _, headers = _auth(client)
    created = _queued(client, headers)
    assert client.delete(f"/research/runs/{created['id']}", headers=headers).status_code == 204
    db_session.expire_all()
    job = db_session.get(WorkJob, created["id"])
    assert job.status == "cancelled" and job.cancel_requested
    assert calls == []
    assert client.get(f"/research/runs/{job.id}", headers=headers).status_code == 404


def test_empty_research_does_not_claim_completion(client, db_session, monkeypatch):
    calls = []
    def empty(query, **kwargs):
        calls.append(query)
        return {"results": []}
    monkeypatch.setattr("app.tools.web_search.web_search", empty)
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    saved = client.get(f"/research/runs/{job.id}", headers=headers).json()
    assert saved["status"] in {"failed", "blocked"}
    assert saved["progress"] < 100
    assert not job.proof_json and not saved["report_markdown"]
    assert 1 <= len(calls) <= 3


def test_worker_provider_exception_does_not_persist_secret(client, db_session, monkeypatch):
    def broken(query, **kwargs):
        raise RuntimeError("private-provider-token")
    monkeypatch.setattr("app.tools.web_search.web_search", broken)
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    assert job.status in {"failed", "blocked"}
    assert "private-provider-token" not in str(job.error)
    from app.models import WorkStep
    for step in db_session.query(WorkStep).filter_by(job_id=job.id):
        assert "private-provider-token" not in str(step.error)
    saved = client.get(f"/research/runs/{job.id}", headers=headers)
    assert "private-provider-token" not in saved.text


def test_research_creation_queues_canonical_run_without_provider_io(client, db_session, monkeypatch):
    calls = []

    def search(query, **kwargs):
        calls.append(query)
        return {"results": []}

    monkeypatch.setattr("app.tools.web_search.web_search", search)
    _, headers = _auth(client)
    hub = _project(client, headers)
    response = client.post("/research/runs", headers=headers, json={
        "query": "Research sourced company risks", "mode": "deep", "project_id": hub["id"],
    })
    assert response.status_code == 201, response.text
    assert calls == [], "HTTP creation must not execute search provider calls"
    result = response.json()
    assert result["status"] == "queued"
    job = db_session.get(WorkJob, result["work_job_id"])
    assert job is not None and job.project_id == hub["id"]
    assert job.status == "pending"
    assert job.goal == "Research sourced company risks"


def test_no_hub_creation_reuses_personal_context_without_search(client, db_session, monkeypatch):
    calls = []
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: calls.append(query))
    _, headers = _auth(client)
    first = client.post("/research/runs", headers=headers, json={"query": "First investigation"}).json()
    second = client.post("/research/runs", headers=headers, json={"query": "Second investigation"}).json()
    assert first["status"] == second["status"] == "queued"
    assert first["project_id"] == second["project_id"]
    assert first["work_job_id"] != second["work_job_id"]
    assert db_session.get(Project, first["project_id"]).name == "Research"
    assert calls == []
    _, other = _auth(client)
    third = client.post("/research/runs", headers=other, json={"query": "Other owner"}).json()
    assert third["project_id"] != first["project_id"]
    assert client.get(f"/research/runs/{first['id']}", headers=other).status_code == 404


def test_each_search_consumes_budget_and_stops_before_next_call(client, db_session, monkeypatch):
    calls = []
    def search(query, **kwargs):
        calls.append((query, kwargs["timeout_seconds"]))
        return {"results": [{"url": "https://example.gov/data", "content": "Observed evidence"}]}
    monkeypatch.setattr("app.tools.web_search.web_search", search)
    _, headers = _auth(client)
    hub = _project(client, headers)
    created = client.post("/research/runs", headers=headers, json={
        "query": "Deep bounded investigation", "mode": "deep", "project_id": hub["id"],
    }).json()
    job = db_session.get(WorkJob, created["id"])
    job.budget_json = validated_budget({"max_tool_calls": 1})
    db_session.commit()
    run_job(db_session, job)
    assert len(calls) == 1
    assert 0 < calls[0][1] <= 30
    assert job.consumed_json["tool_calls"] == 1
    assert job.status == "blocked" and "max_tool_calls" in job.error
    assert not job.proof_json


def test_search_result_after_runtime_budget_is_not_completion(client, db_session, monkeypatch):
    calls = []
    job = None
    def search(query, **kwargs):
        calls.append(query)
        job.started_at = datetime.now(timezone.utc) - timedelta(seconds=700)
        db_session.commit()
        return {"results": [{"url": "https://example.gov/data", "content": "Late response"}]}
    monkeypatch.setattr("app.tools.web_search.web_search", search)
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    assert len(calls) == 1
    assert job.status == "blocked" and "max_runtime_seconds" in job.error
    assert not job.proof_json
    saved = client.get(f"/research/runs/{job.id}", headers=headers).json()
    assert saved["status"] == "blocked" and not saved["report_markdown"]


def test_provider_error_envelope_is_redacted_from_partial_report(client, db_session, monkeypatch):
    calls = []
    def search(query, **kwargs):
        calls.append(query)
        if len(calls) == 1:
            return {"results": [{"url": "https://example.gov/data", "content": "Observed evidence"}]}
        return {"success": False, "error": "private-provider-token", "output": []}
    monkeypatch.setattr("app.tools.web_search.web_search", search)
    _, headers = _auth(client)
    created = client.post("/research/runs", headers=headers, json={"query": "Partial report"}).json()
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    assert job.status == "completed" and job.consumed_json["tool_calls"] == 3
    saved = client.get(f"/research/runs/{job.id}", headers=headers)
    assert saved.json()["warnings"]
    assert "private-provider-token" not in saved.text


def test_cancellation_during_search_prevents_further_provider_calls(client, db_session, monkeypatch):
    calls = []
    _, headers = _auth(client)
    created = client.post("/research/runs", headers=headers, json={"query": "Cancel during search"}).json()
    job = db_session.get(WorkJob, created["id"])
    def search(query, **kwargs):
        calls.append(query)
        response = client.post(f"/work/jobs/{job.id}/cancel", headers=headers)
        assert response.status_code == 200, response.text
        return {"results": [{"url": "https://example.gov/data", "content": "Late result"}]}
    monkeypatch.setattr("app.tools.web_search.web_search", search)
    run_job(db_session, job)
    assert len(calls) == 1
    db_session.refresh(job)
    assert job.status == "cancelled" and not job.proof_json
    assert not client.get(f"/research/runs/{job.id}", headers=headers).json()["report_markdown"]


def test_final_verifier_rejects_changed_persisted_research_result(client, db_session, monkeypatch):
    from app.models import WorkStep
    from app.services import work_core
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: {"results": [{
        "url": "https://example.gov/data", "content": "Observed evidence",
    }]})
    original = work_core._run_internal
    def tamper(db, job, step):
        if step.kind == "verification":
            source = db.query(WorkStep).filter_by(job_id=job.id, capability="research").one()
            source.result_json = {**source.result_json, "report_markdown": "Invented replacement"}
            db.commit()
        return original(db, job, step)
    monkeypatch.setattr(work_core, "_run_internal", tamper)
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    assert job.status == "failed" and not job.proof_json
    assert not job.verification_json["verified"]


def test_final_verifier_rejects_changed_deliverable_snapshot(client, db_session, monkeypatch):
    from app.models import EditableArtifactVersion
    from app.services import work_core
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: {"results": [{
        "url": "https://example.gov/data", "content": "Observed evidence",
    }]})
    original = work_core._run_internal
    def tamper(db, job, step):
        if step.kind == "verification" and job.artifacts_json:
            snapshot = db.query(EditableArtifactVersion).filter_by(
                artifact_id=job.artifacts_json[0]["id"], version=1,
            ).one()
            snapshot.content = "Changed source snapshot"
            db.commit()
        return original(db, job, step)
    monkeypatch.setattr(work_core, "_run_internal", tamper)
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    assert job.status == "failed" and not job.proof_json
    assert not job.verification_json["verified"]


def test_research_deliverable_recovery_keeps_one_original_version(client, db_session, monkeypatch):
    from app.models import EditableArtifact, EditableArtifactVersion
    from app.services import work_core
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: {"results": [{
        "url": "https://example.gov/data", "content": "Observed evidence",
    }]})
    original = work_core._run_internal
    def fail_final_once(db, job, step):
        if step.kind == "verification" and job.artifacts_json:
            raise RuntimeError("Injected interruption after saved Deliverable")
        return original(db, job, step)
    monkeypatch.setattr(work_core, "_run_internal", fail_final_once)
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    assert job.status == "failed" and len(job.artifacts_json) == 1
    artifact_id = job.artifacts_json[0]["id"]
    monkeypatch.setattr(work_core, "_run_internal", original)
    work_core.resume_job(db_session, job)
    assert job.status == "completed", job.error
    assert job.artifacts_json[0]["id"] == artifact_id
    assert db_session.query(EditableArtifact).filter_by(id=artifact_id).count() == 1
    assert db_session.query(EditableArtifactVersion).filter_by(artifact_id=artifact_id).count() == 1


def test_timed_out_search_cannot_complete_research_or_create_proof(client, db_session, monkeypatch):
    from pathlib import Path

    from app.services.work_search_runtime import search_in_subprocess
    child = Path(__file__).with_name("fixtures") / "work_search_slow.py"
    monkeypatch.setattr("app.services.work_search_runtime.search_work_web",
                        lambda query, timeout_seconds: search_in_subprocess(query, 0.3, child_path=child))
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    assert job.status == "failed" and not job.proof_json and not job.artifacts_json
    saved = client.get(f"/research/runs/{job.id}", headers=headers).json()
    assert saved["status"] == "failed" and not saved["report_markdown"]


def test_completed_research_without_matching_proof_is_not_completed(client, db_session, monkeypatch):
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: {"results": [{
        "url": "https://example.gov/data", "content": "Observed evidence",
    }]})
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    assert job.status == "completed"
    original = job.proof_json
    for proof in [None, {**original, "job_id": "other-run"}, {**original, "steps": []},
                  {**original, "project_id": "other-hub"}, {**original, "verification": {"verified": False}},
                  {**original, "steps": [{**item, "observation_ids": ["foreign-observation"]} for item in original["steps"]]},
                  {**original, "steps": [{**item, "step_id": []} for item in original["steps"]]}]:
        job.proof_json = proof
        db_session.commit()
        result = client.get(f"/research/runs/{job.id}", headers=headers).json()
        assert result["status"] == "needs_attention" and result["proof_available"] is False
    job.proof_json = original
    db_session.commit()
    assert client.get(f"/research/runs/{job.id}", headers=headers).json()["status"] == "completed"


def test_research_completion_requires_typed_verification(client, db_session, monkeypatch):
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: {"results": [{
        "url": "https://example.gov/data", "content": "Observed evidence",
    }]})
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    run_job(db_session, job)
    original = job.verification_json
    for verification in [None, [], "verified", {"verified": "false"}, {"verified": 1}]:
        job.verification_json = verification
        db_session.commit()
        response = client.get(f"/research/runs/{job.id}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "needs_attention"
        assert response.json()["proof_available"] is False
    job.verification_json = original
    db_session.commit()
    assert client.get(f"/research/runs/{job.id}", headers=headers).json()["proof_available"] is True


def test_malformed_plan_cannot_resolve_canonical_research(client, db_session):
    from app.models import ResearchRunRecord
    from app.services.research_work import linked_job

    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    row = db_session.get(ResearchRunRecord, created["id"])
    for plan in [None, [], "research"]:
        job.plan_json = plan
        db_session.commit()
        assert linked_job(db_session, row) is None


def test_edited_search_plan_is_persisted_and_executed(client, db_session, monkeypatch):
    from app.models import WorkStep

    calls = []
    def search(query, **kwargs):
        calls.append(query)
        return {"results": [{"url": "https://example.gov/data", "content": "Observed evidence"}]}
    monkeypatch.setattr("app.tools.web_search.web_search", search)
    _, headers = _auth(client)
    response = client.post("/research/runs", headers=headers, json={
        "query": "Investigate evidence", "mode": "deep",
        "search_queries": ["  audited primary evidence  ", "contradictory source evidence"],
    })
    assert response.status_code == 201, response.text
    expected = ["audited primary evidence", "contradictory source evidence"]
    assert response.json()["search_queries"] == expected and calls == []
    job = db_session.get(WorkJob, response.json()["id"])
    step = db_session.query(WorkStep).filter_by(job_id=job.id, capability="research").one()
    assert step.input_json["search_queries"] == expected
    run_job(db_session, job)
    assert calls == expected
    saved = client.get(f"/research/runs/{job.id}", headers=headers).json()
    assert saved["status"] == "completed" and saved["proof_available"] is True
    assert saved["search_queries"] == expected


def test_invalid_edited_plans_rejected_before_admission(client, db_session):
    _, headers = _auth(client)
    before = db_session.query(WorkJob).count()
    for queries in [[], [" "], ["duplicate", " duplicate "], ["x" * 2001], [str(i) for i in range(7)]]:
        response = client.post("/research/runs", headers=headers, json={
            "query": "Evidence", "search_queries": queries,
        })
        assert response.status_code == 422, response.text
    assert db_session.query(WorkJob).count() == before


def test_queued_plan_revision_versions_and_execution(client, db_session, monkeypatch):
    from app.models import WorkCheckpoint, WorkJobEvent
    calls = []
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: (
        calls.append(query) or {"results": [{"url": "https://example.gov/data", "content": "Evidence"}]}
    ))
    _, headers = _auth(client)
    created = _queued(client, headers)
    assert created["plan_revision_allowed"] is True
    payload = {"search_queries": ["revised evidence"], "expected_version": created["version"]}
    response = client.put(f"/research/runs/{created['id']}/plan", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["version"] == created["version"] + 1
    trail = db_session.query(WorkJobEvent).filter_by(job_id=created["id"], event_type="RESEARCH_PLAN_REVISED").one()
    assert trail.payload_json["previous_queries"] == created["search_queries"]
    assert trail.payload_json["search_queries"] == ["revised evidence"]
    snapshot = db_session.query(WorkCheckpoint).filter_by(job_id=created["id"]).order_by(WorkCheckpoint.sequence.desc()).first()
    assert snapshot.state_json["job"]["version"] == response.json()["version"]
    assert snapshot.state_json["research"]["source_inputs"][0]["input"]["search_queries"] == ["revised evidence"]
    assert client.put(f"/research/runs/{created['id']}/plan", headers=headers, json=payload).status_code == 409
    job = db_session.get(WorkJob, created["id"])
    db_session.refresh(job)
    run_job(db_session, job)
    assert job.status == "completed" and calls == ["revised evidence"]
    assert client.get(f"/research/runs/{job.id}", headers=headers).json()["plan_revision_allowed"] is False
    payload["expected_version"] = job.version
    assert client.put(f"/research/runs/{created['id']}/plan", headers=headers, json=payload).status_code == 409


def test_active_worker_and_started_evidence_deny_plan_revision(client, db_session):
    from app.models import WorkStep
    from app.services import work_runner
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    token = work_runner.claim(db_session, job)
    assert client.get(f"/research/runs/{job.id}", headers=headers).json()["worker_active"] is True
    assert client.get(f"/research/runs/{job.id}", headers=headers).json()["plan_revision_allowed"] is False
    payload = {"search_queries": ["unsafe overwrite"], "expected_version": job.version}
    assert client.put(f"/research/runs/{job.id}/plan", headers=headers, json=payload).status_code == 409
    work_runner.release(db_session, job.id, token)
    db_session.refresh(job)
    step = db_session.query(WorkStep).filter_by(job_id=job.id, capability="research").one()
    step.attempts = 1
    db_session.commit()
    assert client.get(f"/research/runs/{job.id}", headers=headers).json()["plan_revision_allowed"] is False
    assert client.put(f"/research/runs/{job.id}/plan", headers=headers, json=payload).status_code == 409
    db_session.refresh(job)
    assert job.version == payload["expected_version"]


def test_research_plan_revision_is_owner_scoped(client, db_session):
    from app.models import WorkJobEvent
    _, headers = _auth(client)
    created = _queued(client, headers)
    _, stranger = _auth(client)
    payload = {"search_queries": ["other tenant query"], "expected_version": created["version"]}
    assert client.put(f"/research/runs/{created['id']}/plan", headers=stranger, json=payload).status_code == 404
    assert client.put(f"/research/runs/{created['id']}/plan", json=payload).status_code == 401
    saved = client.get(f"/research/runs/{created['id']}", headers=headers).json()
    assert saved["version"] == created["version"]
    assert saved["search_queries"] == created["search_queries"]
    assert db_session.query(WorkJobEvent).filter_by(job_id=created["id"], event_type="RESEARCH_PLAN_REVISED").count() == 0


def test_research_step_projection_is_persisted_and_error_safe(client, db_session):
    from app.models import WorkStep
    _, headers = _auth(client)
    created = _queued(client, headers)
    assert all(step["status"] == "pending" and step["attempts"] == 0 for step in created["steps"])
    source = db_session.query(WorkStep).filter_by(job_id=created["id"], capability="research").one()
    source.error = "Provider failure with synthetic-private-token"
    source.verification_json = {"verified": "false"}
    db_session.commit()
    response = client.get(f"/research/runs/{created['id']}", headers=headers)
    assert response.status_code == 200
    assert "synthetic-private-token" not in response.text
    assert response.json()["steps"][0]["verified"] is False
    assert response.json()["steps"][0]["error"]


def test_research_budget_projection_excludes_untrusted_metadata(client, db_session):
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    job.budget_json = {"max_tool_calls": 6, "max_model_calls": True, "max_total_cost_usd": -1, "private_token": "synthetic-secret"}
    job.consumed_json = {"tool_calls": 2, "model_cost_usd": "unmeasured", "private_token": "synthetic-secret"}
    db_session.commit()
    response = client.get(f"/research/runs/{job.id}", headers=headers)
    assert response.status_code == 200
    assert response.json()["budget"] == {"max_tool_calls": 6}
    assert response.json()["consumed"] == {"tool_calls": 2}
    assert "synthetic-secret" not in response.text


def test_research_execution_status_reuses_public_heartbeat(client, db_session):
    from app.services.runtime_heartbeat import record_heartbeat
    _, headers = _auth(client)
    created = _queued(client, headers)
    assert created["worker_active"] is False
    assert created["execution_service"]["status"] == "missing"
    for phase, age, expected in [("idle", 0, "available"), ("idle", 120, "stale"), ("error", 0, "error")]:
        record_heartbeat(db_session, "synthetic-private-worker-id", "worker", phase, 1,
                         error_type="synthetic-private-provider-error",
                         observed_at=datetime.now(timezone.utc) - timedelta(seconds=age))
        response = client.get(f"/research/runs/{created['id']}", headers=headers)
        assert response.status_code == 200
        assert response.json()["execution_service"]["status"] == expected
        assert "synthetic-private" not in response.text


def test_research_cancel_retains_saved_history(client, db_session):
    _, headers = _auth(client)
    created = _queued(client, headers)
    assert client.post(f"/work/jobs/{created['id']}/cancel", headers=headers).status_code == 200
    saved = client.get(f"/research/runs/{created['id']}", headers=headers)
    assert saved.status_code == 200
    assert saved.json()["status"] == "cancelled" and saved.json()["proof_available"] is False
    assert any(row["id"] == created["id"] for row in client.get("/research/runs", headers=headers).json()["runs"])


def test_research_http_recovery_cannot_reset_exhausted_attempts(client, db_session):
    from app.models import WorkStep
    _, headers = _auth(client)
    created = _queued(client, headers)
    job = db_session.get(WorkJob, created["id"])
    source = db_session.query(WorkStep).filter_by(job_id=job.id, capability="research").one()
    source.status = "failed"
    source.attempts = source.max_attempts
    job.status = "failed"
    db_session.commit()
    response = client.post(f"/work/jobs/{job.id}/resume", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "blocked"
    db_session.refresh(source)
    db_session.refresh(job)
    assert source.attempts == source.max_attempts and not job.proof_json
    assert job.consumed_json["retries"] == 1


def test_revision_checkpoint_failure_rolls_back_plan_and_trail(client, db_session, monkeypatch):
    import pytest

    from app.models import ResearchRunRecord, WorkCheckpoint, WorkJobEvent, WorkStep
    from app.services.research_work import revise_search_plan
    from app.services.work_core import checkpoint as real_checkpoint

    _, headers = _auth(client)
    created = _queued(client, headers)
    row = db_session.get(ResearchRunRecord, created["id"])
    before = db_session.query(WorkCheckpoint).filter_by(job_id=row.id).count()
    def fail_checkpoint(*args, **kwargs):
        real_checkpoint(*args, **kwargs)
        raise RuntimeError("Injected checkpoint persistence failure")
    monkeypatch.setattr("app.services.research_work.checkpoint", fail_checkpoint)
    with pytest.raises(RuntimeError, match="checkpoint persistence"):
        revise_search_plan(db_session, row, ["replacement evidence"], created["version"])
    db_session.expire_all()
    job = db_session.get(WorkJob, row.id)
    source = db_session.query(WorkStep).filter_by(job_id=row.id, capability="research").one()
    assert job.version == created["version"]
    assert row.search_queries_json == source.input_json["search_queries"] == created["search_queries"]
    assert db_session.query(WorkCheckpoint).filter_by(job_id=row.id).count() == before
    assert db_session.query(WorkJobEvent).filter_by(job_id=row.id, event_type="RESEARCH_PLAN_REVISED").count() == 0


def test_admission_checkpoint_failure_cannot_leave_queued_research(client, db_session, monkeypatch):
    import pytest

    from app.models import ResearchRunRecord, WorkCheckpoint, WorkJobEvent, WorkStep
    from app.services.research_work import enqueue_research
    from app.services.work_core import checkpoint as real_checkpoint

    username, headers = _auth(client)
    hub = _project(client, headers)
    tables = [WorkJob, WorkStep, WorkJobEvent, ResearchRunRecord, WorkCheckpoint]
    before = {table: db_session.query(table).count() for table in tables}

    def fail_checkpoint(*args, **kwargs):
        real_checkpoint(*args, **kwargs)
        raise RuntimeError("Injected initial checkpoint failure after flush")

    monkeypatch.setattr("app.services.research_work.checkpoint", fail_checkpoint)
    with pytest.raises(RuntimeError, match="initial checkpoint failure"):
        enqueue_research(db_session, username, hub["id"], "Check admission durability", "quick")
    db_session.expire_all()
    assert {table: db_session.query(table).count() for table in tables} == before
    assert db_session.get(Project, hub["id"]) is not None


def test_admission_persists_initial_checkpoint_with_exact_plan(client, db_session):
    from app.models import WorkCheckpoint, WorkJobEvent

    _, headers = _auth(client)
    created = _queued(client, headers)
    snapshots = db_session.query(WorkCheckpoint).filter_by(job_id=created["id"]).all()
    assert len(snapshots) == 1
    state = snapshots[0].state_json
    assert state["job"]["status"] == "pending"
    assert state["research"]["source_inputs"][0]["input"]["search_queries"] == created["search_queries"]
    assert len(state["steps"]) == len(created["steps"]) == 5
    assert db_session.query(WorkJobEvent).filter_by(job_id=created["id"], event_type="CHECKPOINT_CREATED").count() == 1


def test_shared_work_admission_checkpoint_failure_rolls_back_all_rows(client, db_session, monkeypatch):
    import pytest

    from app.models import WorkCheckpoint, WorkJobEvent, WorkStep
    from app.services import work_core

    username, headers = _auth(client)
    hub = _project(client, headers)
    tables = [WorkJob, WorkStep, WorkJobEvent, WorkCheckpoint]
    before = {table: db_session.query(table).count() for table in tables}
    real_checkpoint = work_core.checkpoint

    def fail_checkpoint(*args, **kwargs):
        real_checkpoint(*args, **kwargs)
        raise RuntimeError("Injected shared admission failure after flush")

    monkeypatch.setattr(work_core, "checkpoint", fail_checkpoint)
    with pytest.raises(RuntimeError, match="shared admission failure"):
        work_core.create_job(db_session, username, hub["id"], "Research public evidence")
    db_session.expire_all()
    assert {table: db_session.query(table).count() for table in tables} == before
