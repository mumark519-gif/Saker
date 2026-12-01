
from auth_support import _auth
from test_work_core import _project

from app.models import AuditLogRecord, WorkJob
from app.services import chat_work






def test_chat_auto_repository_work_is_routed_to_falcon_build(client):
    _, headers = _auth(client)
    project = _project(client, headers)
    chat_id = client.post('/create_chat', headers=headers, json={'title': 'Repository review'}).json()['chat_id']
    client.post(f'/chat/{chat_id}/project/{project["id"]}', headers=headers)
    response = client.post(f'/chat/{chat_id}/work/auto', headers=headers, json={
        'goal': 'Fix the failing tests in my repository',
    })
    assert response.status_code == 200, response.text
    assert response.json()['route'] == 'chat' and response.json()['reason'] == 'falcon_build'
    assert response.json()['job'] is None


def test_conversation_work_history_is_durable_paginated_and_owner_scoped(client, db_session):
    username, headers = _auth(client)
    project = _project(client, headers)
    chat_id = client.post('/create_chat', headers=headers, json={'title': 'Work history'}).json()['chat_id']
    other_chat = client.post('/create_chat', headers=headers, json={'title': 'Other discussion'}).json()['chat_id']
    jobs = []
    for index in range(3):
        response = client.post(f'/chat/{chat_id}/work', headers=headers,
                               json={'project_id': project['id'], 'goal': f'Prepare project report {index}'})
        assert response.status_code == 201, response.text
        jobs.append(response.json()['id'])
    assert client.post(f'/chat/{other_chat}/work', headers=headers,
                       json={'project_id': project['id'], 'goal': 'Other conversation report'}).status_code == 201
    # Audit pruning cannot break this persistent relationship.
    db_session.query(AuditLogRecord).filter_by(username=username, event='chat.work_created').delete()
    db_session.commit()
    first = client.get(f'/chat/{chat_id}/work?limit=2', headers=headers)
    assert first.status_code == 200, first.text
    page = first.json()
    assert [job['id'] for job in page['jobs']] == list(reversed(jobs))[0:2]
    assert page['has_more'] is True and page['next_offset'] == 2
    assert all('steps' not in job for job in page['jobs'])
    second = client.get(f'/v1/chat/{chat_id}/work?limit=2&offset=2', headers=headers).json()
    assert [job['id'] for job in second['jobs']] == [jobs[0]]
    assert second['has_more'] is False and second['next_offset'] is None
    _, outsider = _auth(client)
    assert client.get(f'/chat/{chat_id}/work', headers=outsider).status_code == 404
    assert client.get(f'/chat/{chat_id}/work').status_code == 401
    for query in ('limit=26', 'offset=-1', 'offset=10001'):
        assert client.get(f'/chat/{chat_id}/work?{query}', headers=headers).status_code == 422


def test_account_limit_blocks_handoff_before_provider_or_job_creation(client, db_session, monkeypatch):
    _, headers = _auth(client)
    project = _project(client, headers)
    chat_id = client.post('/create_chat', headers=headers, json={'title': 'Account limit'}).json()['chat_id']
    def exhausted(*_):
        raise PermissionError('Monthly request limit reached')
    def forbidden(*_):
        raise AssertionError('Provider called after account limit denial')
    monkeypatch.setattr(chat_work, 'enforce_plan_limit', exhausted)
    monkeypatch.setattr(chat_work, 'create_job', forbidden)
    count = db_session.query(WorkJob).count()
    response = client.post(f'/chat/{chat_id}/work', headers=headers,
                           json={'project_id': project['id'], 'goal': 'Create a company report'})
    assert response.status_code == 429
    assert db_session.query(WorkJob).count() == count
