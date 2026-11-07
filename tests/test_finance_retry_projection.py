"""Finance recovery uses canonical Work, retaining legacy history as evidence."""
from datetime import datetime, timedelta, timezone

import pytest
from billing_support import paid_auth
from test_finance_api import _auth
from test_finance_workflow import _provider

from app.database import SessionLocal
from app.finance import data
from app.finance.workflow import FINANCE_WORKFLOW
from app.models import AgentTask, AgentTaskEvent, WorkJob, WorkStep
from app.services import work_core


@pytest.mark.parametrize("status", ["failed", "running"])
def test_legacy_retry_creates_one_work_run_and_retains_original(client, monkeypatch, status):
    monkeypatch.setattr(data, "create_finance_data_provider", _provider)
    username, headers = paid_auth(client)
    moment = datetime.now(timezone.utc) - timedelta(hours=2)
    with SessionLocal() as db:
        db.add(AgentTask(id="legacy-retry", username=username, goal="Analyze NVDA", status=status,
                         input_json={"workflow": FINANCE_WORKFLOW, "primary_symbol": "NVDA",
                                     "artifacts": {"spreadsheet": False, "memo": False}},
                         updated_at=moment, started_at=moment))
        db.commit()
    _, stranger = _auth(client)
    assert client.post("/finance/runs/legacy-retry/retry", headers=stranger).status_code == 404
    response = client.post("/finance/runs/legacy-retry/retry", headers=headers)
    assert response.status_code == 200, response.text
    retry = response.json()
    assert retry["retry_of"] == "legacy-retry" and retry["work_job_id"] == retry["id"]
    assert retry["status"] == "queued"
    duplicate = client.post("/finance/runs/legacy-retry/retry", headers=headers)
    assert duplicate.status_code == 200 and duplicate.json()["id"] == retry["id"]
    with SessionLocal() as worker:
        assert worker.query(AgentTask).count() == 1
        assert worker.query(WorkJob).count() == 1
        assert worker.get(AgentTask, "legacy-retry").status == "failed"
        assert worker.query(AgentTaskEvent).filter_by(event_type="retry_created").count() == 1
        assert work_core.process_next_work_run(worker).status == "completed"
    completed = client.get(f"/finance/runs/{retry['id']}", headers=headers).json()
    assert completed["proof_available"] and completed["output"]["primary_symbol"] == "NVDA"
    assert client.get("/finance/runs/legacy-retry", headers=headers).json()["status"] == "failed"


def test_failed_work_recovery_keeps_identity_and_budget(client, monkeypatch):
    monkeypatch.setattr(data, "create_finance_data_provider", _provider)
    _, headers = paid_auth(client)
    original = client.post("/finance/runs", headers=headers, json={
        "primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False},
    }).json()
    with SessionLocal() as db:
        job = db.get(WorkJob, original["id"])
        job.status = "blocked"
        source = db.query(WorkStep).filter_by(job_id=job.id, capability="finance").one()
        source.status = "failed"
        source.attempts = 1
        job.current_step_id = source.id
        db.commit()
    resumed = client.post(f"/finance/runs/{original['id']}/retry", headers=headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["id"] == original["id"] and resumed.json()["status"] == "queued"
    with SessionLocal() as worker:
        job = worker.get(WorkJob, original["id"])
        assert job.consumed_json["retries"] == 1
        assert worker.query(WorkJob).count() == 1 and worker.query(AgentTask).count() == 0
        assert work_core.process_next_work_run(worker).status == "completed"
    assert client.get(f"/finance/runs/{original['id']}", headers=headers).json()["proof_available"]
    assert client.post(f"/finance/runs/{original['id']}/retry", headers=headers).status_code == 409


def test_retry_cannot_bypass_cooldown_or_free_entitlement(client):
    username, free = _auth(client)
    with SessionLocal() as db:
        db.add(AgentTask(id="free-legacy", username=username, goal="Analyze NVDA", status="failed",
                         input_json={"workflow": FINANCE_WORKFLOW, "primary_symbol": "NVDA"}))
        db.commit()
    assert client.post("/finance/runs/free-legacy/retry", headers=free).status_code == 403
    _, headers = paid_auth(client)
    original = client.post("/finance/runs", headers=headers, json={"primary_symbol": "NVDA"}).json()
    with SessionLocal() as db:
        job = db.get(WorkJob, original["id"])
        job.status = "blocked"
        job.retry_after = datetime.now(timezone.utc) + timedelta(hours=1)
        db.commit()
    assert client.post(f"/finance/runs/{original['id']}/retry", headers=headers).status_code == 409
    saved = client.get(f"/finance/runs/{original['id']}", headers=headers).json()
    assert saved["retry_after"].endswith("+00:00")
    with SessionLocal() as db:
        job = db.get(WorkJob, original["id"])
        assert job.status == "blocked" and not job.consumed_json


def test_legacy_retry_checkpoint_failure_rolls_back_stale_transition(client, monkeypatch):
    username, headers = paid_auth(client)
    with SessionLocal() as db:
        db.add(AgentTask(id="stale-rollback", username=username, goal="Analyze NVDA", status="running",
                         updated_at=datetime.now(timezone.utc) - timedelta(hours=2),
                         input_json={"workflow": FINANCE_WORKFLOW, "primary_symbol": "NVDA"}))
        db.commit()
    def fail(*args, **kwargs):
        raise RuntimeError("checkpoint unavailable")
    monkeypatch.setattr(work_core, "checkpoint", fail)
    with pytest.raises(RuntimeError, match="checkpoint unavailable"):
        client.post("/finance/runs/stale-rollback/retry", headers=headers)
    with SessionLocal() as db:
        assert db.get(AgentTask, "stale-rollback").status == "running"
        assert db.query(WorkJob).count() == db.query(AgentTaskEvent).count() == 0
