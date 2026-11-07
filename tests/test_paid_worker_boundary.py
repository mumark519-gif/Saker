"""Durable workers revalidate paid access without losing recovery evidence."""
import pytest
from billing_support import paid_auth
from test_work_core import _verified_plan

from app.database import SessionLocal
from app.models import Subscription, WorkCheckpoint, WorkJob, WorkJobEvent, WorkStep
from app.services import work_core, work_kernel_v1


def _subscription_status(status):
    # Independent session models an asynchronous billing webhook. Worker
    # sessions must not reuse a previously cached active subscription.
    with SessionLocal() as db:
        db.query(Subscription).update({Subscription.status: status})
        db.commit()


def _admit(client, monkeypatch, kind='general'):
    _, headers = paid_auth(client)
    project = client.post('/projects', headers=headers, json={'name': 'Worker paid boundary'}).json()
    monkeypatch.setattr(work_core.planner, 'create', _verified_plan)
    response = client.post('/work/jobs', headers=headers,
                           json={'project_id': project['id'], 'goal': 'Prepare verified work', 'kind': kind,
                                 'permissions': ['read_repo', 'run_tests']})
    assert response.status_code == 201, response.text
    return response.json()['id'], headers


@pytest.mark.parametrize('kind', ['general', 'coding_v1'])
def test_downgraded_queued_worker_pauses_before_execution(client, db_session, monkeypatch, kind):
    job_id, headers = _admit(client, monkeypatch, kind)
    job = db_session.get(WorkJob, job_id)
    # Populate the identity map before the external subscription update.
    cached = db_session.query(Subscription).first()
    assert cached.status == 'active'
    _subscription_status('past_due')

    def forbidden(*args, **kwargs):
        raise AssertionError('Worker executed after paid access was revoked')

    monkeypatch.setattr(work_core, '_execute_step', forbidden)
    monkeypatch.setattr(work_kernel_v1, '_action', forbidden)
    pickup = work_kernel_v1.process_next_coding_run if kind == 'coding_v1' else work_core.process_next_work_run
    result = pickup(db_session)
    assert result.id == job_id
    assert result.status == 'paused'
    assert result.started_at is None and result.completed_at is None
    assert result.runner_token is None
    assert db_session.query(WorkCheckpoint).filter_by(job_id=job_id).count() >= 2
    event = db_session.query(WorkJobEvent).filter_by(
        job_id=job_id, event_type='EXECUTION_ENTITLEMENT_REQUIRED').one()
    assert event.payload_json['features'] == (['work', 'code'] if kind == 'coding_v1' else ['work'])
    assert pickup(db_session) is None  # No repeated pickup/spin while unpaid.
    resume = work_kernel_v1.resume_coding_job if kind == 'coding_v1' else work_core.resume_job
    assert resume(db_session, job).status == 'paused'
    assert db_session.query(WorkJobEvent).filter_by(
        job_id=job_id, event_type='EXECUTION_ENTITLEMENT_REQUIRED').count() == 1
    assert client.get(f'/work/jobs/{job_id}', headers=headers).status_code == 200
    assert client.post(f'/work/jobs/{job_id}/cancel', headers=headers).status_code == 200


def test_general_worker_pauses_between_steps_and_can_resume_after_payment(client, db_session, monkeypatch):
    job_id, headers = _admit(client, monkeypatch)
    job = db_session.get(WorkJob, job_id)
    original = work_core._execute_step
    executed = []

    def execute_then_revoke(db, run, step):
        result = original(db, run, step)
        executed.append(step.id)
        _subscription_status('past_due')
        return result

    monkeypatch.setattr(work_core, '_execute_step', execute_then_revoke)
    work_core.run_job(db_session, job)
    assert job.status == 'paused' and len(executed) == 1
    steps = db_session.query(WorkStep).filter_by(job_id=job_id).order_by(WorkStep.position).all()
    assert steps[0].status == 'completed'
    assert all(step.status == 'pending' and step.attempts == 0 for step in steps[1:])
    checkpoint = db_session.query(WorkCheckpoint).filter_by(job_id=job_id).order_by(WorkCheckpoint.sequence.desc()).first()
    assert checkpoint.state_json['job']['status'] == 'paused'
    assert checkpoint.state_json['steps'][0]['status'] == 'completed'
    _subscription_status('active')
    monkeypatch.setattr(work_core, '_execute_step', original)
    response = client.post(f'/work/jobs/{job_id}/resume', headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'completed'


def test_coding_worker_pauses_between_phases_without_running_tests(client, db_session, monkeypatch):
    job_id, _ = _admit(client, monkeypatch, 'coding_v1')
    job = db_session.get(WorkJob, job_id)
    actions = []

    def inspect_then_revoke(*args, **kwargs):
        actions.append('inspect')
        _subscription_status('past_due')
        return {'files': []}

    def forbidden(*args, **kwargs):
        raise AssertionError('Next coding phase ran after revocation')

    monkeypatch.setattr(work_kernel_v1, '_action', inspect_then_revoke)
    monkeypatch.setattr(work_kernel_v1, '_criterion_run', forbidden)
    work_kernel_v1.run_coding_job(db_session, job)
    assert job.status == 'paused' and job.current_step_id == 'baseline'
    assert actions == ['inspect'] and job.completed_at is None
    assert job.runner_token is None


def test_coding_revocation_during_final_verification_preserves_result_without_completion(client, db_session, monkeypatch):
    job_id, _ = _admit(client, monkeypatch, 'coding_v1')
    job = db_session.get(WorkJob, job_id)
    job.started_at = work_core.now()
    job.status = 'verifying'
    job.current_step_id = 'final_verify'
    db_session.commit()

    def verify_then_revoke(db, run, *args, **kwargs):
        run.criterion_json = {**run.criterion_json, 'observed_verification': {'passed': True}}
        db.commit()
        _subscription_status('past_due')
        return {'passed': True}

    def forbidden(*args, **kwargs):
        raise AssertionError('Completion published after revocation')

    monkeypatch.setattr(work_kernel_v1, '_criterion_run', verify_then_revoke)
    monkeypatch.setattr(work_kernel_v1, '_finish', forbidden)
    work_kernel_v1.run_coding_job(db_session, job)
    assert job.status == 'paused' and job.current_step_id == 'final_verify'
    assert job.criterion_json['observed_verification']['passed'] is True
    assert job.completed_at is None and job.runner_token is None


@pytest.mark.parametrize('kind', ['general', 'coding_v1'])
def test_entitlement_checkpoint_failure_rolls_back_pause_and_audit(client, db_session, monkeypatch, kind):
    job_id, _ = _admit(client, monkeypatch, kind)
    job = db_session.get(WorkJob, job_id)
    original_status = job.status
    original_checkpoints = db_session.query(WorkCheckpoint).filter_by(job_id=job_id).count()
    _subscription_status('past_due')

    def broken_checkpoint(*args, **kwargs):
        raise RuntimeError('Checkpoint storage unavailable')

    monkeypatch.setattr(work_core, 'checkpoint', broken_checkpoint)
    runner = work_kernel_v1.run_coding_job if kind == 'coding_v1' else work_core.run_job
    with pytest.raises(RuntimeError, match='Checkpoint storage unavailable'):
        runner(db_session, job)
    db_session.refresh(job)
    assert job.status == original_status and job.runner_token is None
    assert db_session.query(WorkCheckpoint).filter_by(job_id=job_id).count() == original_checkpoints
    assert db_session.query(WorkJobEvent).filter_by(
        job_id=job_id, event_type='EXECUTION_ENTITLEMENT_REQUIRED').count() == 0
