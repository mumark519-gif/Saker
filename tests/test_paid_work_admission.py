import pytest
from billing_support import grant_paid_code
from test_finance_api import _auth
from test_work_core import _verified_plan

from app.models import (
    CodeWorkspace,
    Project,
    ResearchRunRecord,
    Subscription,
    WorkCheckpoint,
    WorkJob,
    WorkJobEvent,
    WorkStep,
)
from app.services import chat_work, work_core, work_kernel_v1


def _free_project(client, headers):
    response = client.post('/projects', headers=headers, json={'name': 'Admission boundary'})
    assert response.status_code in {200, 201}, response.text
    return response.json()['id']


@pytest.mark.parametrize('prefix', ['', '/api/v1'])
@pytest.mark.parametrize('kind', ['general', 'coding_v1'])
def test_free_work_admission_never_plans_or_persists(client, db_session, monkeypatch, prefix, kind):
    _, headers = _auth(client)
    project_id = _free_project(client, headers)

    def forbidden(*args, **kwargs):
        raise AssertionError('Planning or workspace creation before paid admission')

    monkeypatch.setattr(work_core.planner, 'create', forbidden)
    monkeypatch.setattr(work_kernel_v1.code_workspace, 'workspace', forbidden)
    response = client.post(prefix + '/work/jobs', headers=headers,
                           json={'project_id': project_id, 'goal': 'Research an investment report', 'kind': kind})
    assert response.status_code == 403, response.text
    for model in [WorkJob, WorkStep, WorkCheckpoint, WorkJobEvent, CodeWorkspace]:
        assert db_session.query(model).count() == 0
    assert client.post(prefix + '/work/jobs', headers=headers,
                       json={'project_id': 'missing', 'goal': 'Research', 'kind': kind}).status_code == 404


@pytest.mark.parametrize('prefix', ['', '/api/v1'])
def test_free_chat_handoff_denied_before_context_providers(client, db_session, monkeypatch, prefix):
    _, headers = _auth(client)
    project_id = _free_project(client, headers)
    chat_id = client.post('/create_chat', headers=headers, json={'title': 'Owned'}).json()['chat_id']

    def forbidden(*args, **kwargs):
        raise AssertionError('Live source resolution before paid admission')

    monkeypatch.setattr(chat_work, 'resolve_company_context', forbidden)
    monkeypatch.setattr(chat_work, 'resolve_story_context', forbidden)
    response = client.post(prefix + f'/chat/{chat_id}/work', headers=headers,
                           json={'project_id': project_id, 'goal': 'Prepare a report', 'finance_symbol': 'NVDA'})
    assert response.status_code == 403, response.text
    assert db_session.query(WorkJob).count() == 0
    assert client.get(prefix + f'/chat/{chat_id}/work', headers=headers).status_code == 200


def test_paid_admission_and_downgrade_preserve_owned_history_and_cancellation(client, db_session, monkeypatch):
    _, headers = _auth(client)
    project_id = _free_project(client, headers)
    grant_paid_code(client, headers)
    monkeypatch.setattr(work_core.planner, 'create', _verified_plan)
    response = client.post('/work/jobs', headers=headers,
                           json={'project_id': project_id, 'goal': 'Research a sourced report'})
    assert response.status_code == 201, response.text
    job_id = response.json()['id']
    assert response.json()['status'] == 'pending'
    db_session.query(Subscription).first().status = 'past_due'
    db_session.commit()
    for operation in ['run', 'resume']:
        assert client.post(f'/work/jobs/{job_id}/{operation}', headers=headers).status_code == 403
    assert client.get(f'/work/jobs/{job_id}', headers=headers).status_code == 200
    assert client.post(f'/work/jobs/{job_id}/cancel', headers=headers).status_code == 200
    assert db_session.query(WorkCheckpoint).filter_by(job_id=job_id).count() >= 1


@pytest.mark.parametrize('prefix', ['', '/api/v1'])
def test_free_durable_research_denied_before_personal_project(client, db_session, monkeypatch, prefix):
    from app.api import research

    _, headers = _auth(client)

    def forbidden(*args, **kwargs):
        raise AssertionError('Research project creation before paid admission')

    monkeypatch.setattr(research, 'personal_research_hub', forbidden)
    monkeypatch.setattr(research, 'enqueue_research', forbidden)
    response = client.post(prefix + '/research/runs', headers=headers,
                           json={'query': 'Research a sourced investment report'})
    assert response.status_code == 403, response.text
    for model in [Project, ResearchRunRecord, WorkJob]:
        assert db_session.query(model).count() == 0
    assert client.post(prefix + '/research/runs', headers=headers,
                       json={'query': 'Research', 'project_id': 'missing'}).status_code == 404
