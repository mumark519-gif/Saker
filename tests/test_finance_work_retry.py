"""Finance quota recovery uses persisted eligibility on the existing Work queue."""
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from billing_support import paid_auth
from test_finance_work import _create
from test_finance_workflow import _provider
from test_work_core import _project

from app.database import SessionLocal
from app.finance import data
from app.finance.data import FinanceDataRateLimitError
from app.models import Subscription, WorkCheckpoint, WorkJob, WorkJobEvent, WorkStep
from app.services import work_core


def _quota_job(client, monkeypatch, *, hint=None, budget=None):
    provider = _provider()
    original = provider.get_company_overview
    calls = []

    def limited(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise FinanceDataRateLimitError("PRIVATE-PROVIDER-KEY", retry_after_seconds=hint)
        return original(*args, **kwargs)

    monkeypatch.setattr(provider, "get_company_overview", limited)
    monkeypatch.setattr(data, "create_finance_data_provider", lambda: provider)
    _, headers = paid_auth(client)
    project = _project(client, headers)
    created = _create(client, headers, project, **({"budget": budget} if budget else {}))
    with SessionLocal() as worker:
        assert work_core.process_next_work_run(worker).id == created["id"]
    return created["id"], headers, calls


def _make_due(job_id):
    # Model persisted scheduler eligibility without waiting five real minutes.
    with SessionLocal() as db:
        job = db.get(WorkJob, job_id)
        job.retry_after = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()


def test_quota_retry_survives_session_restart_and_keeps_verified_prior_steps(client, monkeypatch):
    job_id, headers, calls = _quota_job(client, monkeypatch)
    waiting = client.get(f"/work/jobs/{job_id}", headers=headers).json()
    assert waiting["status"] == "pending" and waiting["worker_active"] is False
    assert waiting["retry_after"] and waiting["consumed"]["retries"] == 1
    assert datetime.fromisoformat(waiting["retry_after"]).utcoffset() == timedelta(0)
    assert waiting["consumed"]["tool_calls"] == 1 and waiting["artifacts"] == []
    assert waiting["proof_available"] is False and "PRIVATE-PROVIDER-KEY" not in str(waiting)
    context_id = next(step["id"] for step in waiting["steps"] if step["kind"] == "context")
    with SessionLocal() as restarted:
        assert work_core.process_next_work_run(restarted) is None
        checkpoint = restarted.query(WorkCheckpoint).filter_by(job_id=job_id).order_by(WorkCheckpoint.sequence.desc()).first()
        assert checkpoint.state_json["job"]["retry_after"]
    # Neither run nor resume may bypass the provider cooldown.
    assert client.post(f"/work/jobs/{job_id}/run", headers=headers).json()["status"] == "pending"
    assert client.post(f"/work/jobs/{job_id}/resume", headers=headers).status_code == 409
    assert len(calls) == 1
    _make_due(job_id)
    # A new OS process restores the persisted Run with a controlled provider.
    # This verifies worker independence without claiming cloud deployment.
    script = """
from app.database import SessionLocal
from app.finance import data
from app.services import work_core
from test_finance_workflow import _provider
data.create_finance_data_provider = _provider
with SessionLocal() as worker:
    result = work_core.process_next_work_run(worker)
    assert result is not None and result.status == 'completed', result.status if result else 'missing'
"""
    environment = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent))
    child = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                           env=environment, capture_output=True, text=True, timeout=180)
    assert child.returncode == 0, child.stderr[-4000:]
    with SessionLocal() as restarted:
        assert restarted.get(WorkJob, job_id).status == "completed"
        assert work_core.process_next_work_run(restarted) is None
        assert restarted.get(WorkStep, context_id).attempts == 1
    complete = client.get(f"/work/jobs/{job_id}", headers=headers).json()
    assert complete["proof_available"] is True and complete["retry_after"] is None
    assert complete["consumed"]["retries"] == 1
    assert next(step for step in complete["steps"] if step["capability"] == "finance")["attempts"] == 2


@pytest.mark.parametrize("stop", ["cancel", "pause", "downgrade"])
def test_scheduled_finance_retry_obeys_current_stop_and_paid_state(client, monkeypatch, stop):
    job_id, headers, calls = _quota_job(client, monkeypatch)
    if stop == "downgrade":
        with SessionLocal() as db:
            db.query(Subscription).update({Subscription.status: "past_due"})
            db.commit()
    else:
        assert client.post(f"/work/jobs/{job_id}/{stop}", headers=headers).status_code == 200
    if stop != "cancel":
        _make_due(job_id)
    with SessionLocal() as restarted:
        observed = work_core.process_next_work_run(restarted)
        if stop == "downgrade":
            assert observed.status == "paused"
        else:
            assert observed is None
    assert len(calls) == 1
    persisted = client.get(f"/work/jobs/{job_id}", headers=headers).json()
    assert persisted["status"] == ("cancelled" if stop == "cancel" else "paused")
    assert persisted["proof_available"] is False
    if stop == "cancel":
        assert persisted["retry_after"] is None


@pytest.mark.parametrize("hint,budget", [(86_400, None), (None, {"max_runtime_seconds": 60})])
def test_provider_wait_cannot_extend_runtime_budget(client, monkeypatch, hint, budget):
    job_id, headers, calls = _quota_job(client, monkeypatch, hint=hint, budget=budget)
    observed = client.get(f"/work/jobs/{job_id}", headers=headers).json()
    assert observed["status"] == "blocked" and observed["retry_after"] is None
    assert observed["consumed"].get("retries", 0) == 0 and len(calls) == 1
    assert any(event["type"] == "BUDGET_EXHAUSTED" for event in observed["events"])
    assert "PRIVATE-PROVIDER-KEY" not in str(observed)


def test_repeated_quota_is_bounded_by_persisted_retry_budget(client, monkeypatch):
    job_id, headers, calls = _quota_job(client, monkeypatch, budget={"max_retries": 1})
    def limited(*args, **kwargs):
        raise FinanceDataRateLimitError("PRIVATE-RETRY-CONTENT")
    provider = _provider()
    monkeypatch.setattr(provider, "get_company_overview", limited)
    monkeypatch.setattr(data, "create_finance_data_provider", lambda: provider)
    _make_due(job_id)
    with SessionLocal() as restarted:
        assert work_core.process_next_work_run(restarted).status == "blocked"
        assert work_core.process_next_work_run(restarted) is None
    observed = client.get(f"/work/jobs/{job_id}", headers=headers).json()
    assert observed["consumed"]["retries"] == 1 and observed["retry_after"] is None
    assert observed["artifacts"] == [] and "PRIVATE-RETRY-CONTENT" not in str(observed)


def test_quota_has_three_attempt_ceiling_even_when_retry_budget_remains(client, monkeypatch):
    job_id, headers, _ = _quota_job(client, monkeypatch)
    provider = _provider()
    def limited(*args, **kwargs):
        raise FinanceDataRateLimitError("PRIVATE-QUOTA-DETAIL")
    monkeypatch.setattr(provider, "get_company_overview", limited)
    monkeypatch.setattr(data, "create_finance_data_provider", lambda: provider)
    for expected in ["pending", "failed"]:
        _make_due(job_id)
        with SessionLocal() as restarted:
            assert work_core.process_next_work_run(restarted).status == expected
    observed = client.get(f"/work/jobs/{job_id}", headers=headers).json()
    assert observed["consumed"]["retries"] == 2 and observed["consumed"]["tool_calls"] == 3
    assert observed["retry_after"] is None and observed["proof_available"] is False
    assert "PRIVATE-QUOTA-DETAIL" not in str(observed)


def test_cancellation_during_quota_response_cannot_requeue_the_run(client, monkeypatch):
    _, headers = paid_auth(client)
    project = _project(client, headers)
    created = _create(client, headers, project)
    provider = _provider()
    def cancel_then_limit(*args, **kwargs):
        assert client.post(f"/work/jobs/{created['id']}/cancel", headers=headers).status_code == 200
        raise FinanceDataRateLimitError("PRIVATE-LATE-RESPONSE")
    monkeypatch.setattr(provider, "get_company_overview", cancel_then_limit)
    monkeypatch.setattr(data, "create_finance_data_provider", lambda: provider)
    with SessionLocal() as worker:
        assert work_core.process_next_work_run(worker).status == "cancelled"
        assert work_core.process_next_work_run(worker) is None
    observed = client.get(f"/work/jobs/{created['id']}", headers=headers).json()
    assert observed["retry_after"] is None and observed["consumed"].get("retries", 0) == 0
    assert not any(event["type"] == "FINANCE_RETRY_SCHEDULED" for event in observed["events"])
    assert "PRIVATE-LATE-RESPONSE" not in str(observed)


def test_retry_checkpoint_failure_rolls_back_schedule_budget_and_event(client, monkeypatch):
    original = work_core.checkpoint
    def unavailable(db, job, **kwargs):
        if job.retry_after is not None:
            raise RuntimeError("checkpoint unavailable")
        return original(db, job, **kwargs)
    monkeypatch.setattr(work_core, "checkpoint", unavailable)
    with pytest.raises(RuntimeError, match="checkpoint unavailable"):
        _quota_job(client, monkeypatch)
    with SessionLocal() as restarted:
        job = restarted.query(WorkJob).one()
        assert job.retry_after is None and job.status == "running"
        assert job.runner_token is None and job.consumed_json.get("retries", 0) == 0
        assert restarted.query(WorkJobEvent).filter_by(job_id=job.id, event_type="FINANCE_RETRY_SCHEDULED").count() == 0
        assert all(not row.state_json["job"].get("retry_after")
                   for row in restarted.query(WorkCheckpoint).filter_by(job_id=job.id))
