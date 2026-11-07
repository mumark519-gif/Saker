"""Foreground liveness renewal and takeover compete on the same database token."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session
from test_work_pause_recovery import _create

from app.models import WorkJob
from app.services import work_core, work_runner


def test_foreground_activity_can_renew_unsuperseded_expired_lease(client, monkeypatch, db_session):
    created, _ = _create(client, monkeypatch)
    job = db_session.get(WorkJob, created["id"])
    token = work_runner.claim(db_session, job)
    job.runner_lease_expires_at = work_runner.observed_at() - timedelta(seconds=1)
    db_session.commit()
    work_runner.assert_owned(db_session, job, token)
    db_session.commit()
    db_session.refresh(job)
    assert work_runner.is_active(job)
    assert job.runner_token == token and job.runner_generation == 1
    with Session(bind=db_session.get_bind()) as contender:
        with pytest.raises(HTTPException) as rejected:
            work_runner.claim(contender, contender.get(WorkJob, job.id))
        assert rejected.value.status_code == 409


def test_foreground_renewal_cannot_revive_superseded_or_cancelled_worker(client, monkeypatch, db_session):
    created, _ = _create(client, monkeypatch)
    job = db_session.get(WorkJob, created["id"])
    old = work_runner.claim(db_session, job)
    job.runner_lease_expires_at = work_runner.observed_at() - timedelta(seconds=1)
    db_session.commit()
    with Session(bind=db_session.get_bind()) as contender:
        current = work_runner.claim(contender, contender.get(WorkJob, job.id))
        with pytest.raises(work_runner.RunnerLeaseLost):
            work_runner.assert_owned(db_session, job, old)
        persisted = contender.get(WorkJob, job.id)
        contender.refresh(persisted)
        assert persisted.runner_token == current and persisted.runner_generation == 2
        persisted.cancel_requested = 1
        contender.commit()
        with pytest.raises(work_runner.RunnerLeaseLost):
            work_runner.assert_owned(contender, persisted, current)


@pytest.mark.parametrize("status", ["blocked", "failed", "completed"])
def test_result_commit_preserves_transition_after_unsuperseded_lease_expiry(
    client, monkeypatch, db_session, status,
):
    created, _ = _create(client, monkeypatch)
    job = db_session.get(WorkJob, created["id"])
    token = work_runner.claim(db_session, job)
    job.status = "running"
    job.runner_lease_expires_at = work_runner.observed_at() - timedelta(seconds=1)
    db_session.commit()
    job.status = status
    reset = work_core._runner_context.set((job.id, token))
    try:
        assert work_core._commit_active_run(db_session, job)
    finally:
        work_core._runner_context.reset(reset)
    db_session.refresh(job)
    assert job.status == status
    assert job.runner_token == token
    assert work_runner.is_active(job)


@pytest.mark.parametrize("stop", ["takeover", "cancel"])
def test_result_commit_cannot_publish_after_takeover_or_cancellation(
    client, monkeypatch, db_session, stop,
):
    created, _ = _create(client, monkeypatch)
    job = db_session.get(WorkJob, created["id"])
    token = work_runner.claim(db_session, job)
    job.status = "running"
    job.runner_lease_expires_at = work_runner.observed_at() - timedelta(seconds=1)
    db_session.commit()
    with Session(bind=db_session.get_bind()) as contender:
        persisted = contender.get(WorkJob, job.id)
        if stop == "takeover":
            replacement = work_runner.claim(contender, persisted)
        else:
            persisted.status = "cancelled"
            persisted.cancel_requested = 1
            contender.commit()
        job.status = "completed"
        reset = work_core._runner_context.set((job.id, token))
        try:
            assert not work_core._commit_active_run(db_session, job)
        finally:
            work_core._runner_context.reset(reset)
        contender.refresh(persisted)
        assert persisted.status == ("running" if stop == "takeover" else "cancelled")
        if stop == "takeover":
            assert persisted.runner_token == replacement
