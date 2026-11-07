from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan
from test_work_proof_library import completed_run

from app.models import ConnectorInstallation, EditableArtifact, WorkJob, WorkMission
from app.services import work_core


def test_overview_finds_old_attention_beyond_recent_snapshot_and_is_read_only(client, db_session):
    username, owner = _auth(client)
    hub = _project(client, owner)
    now = datetime.now(timezone.utc)
    old = WorkJob(id=uuid4().hex, username=username, project_id=hub['id'],
                  goal='Old pending review', status='waiting_approval', updated_at=now-timedelta(days=2))
    db_session.add(old)
    for index in range(105):
        db_session.add(WorkJob(id=uuid4().hex, username=username, project_id=hub['id'],
                              goal=f'Recorded completion {index}', status='completed', updated_at=now))
    db_session.commit()
    assert old.id not in {item['id'] for item in client.get('/work/jobs', headers=owner).json()['jobs']}
    response = client.get('/api/v1/work/overview', headers=owner)
    assert response.status_code == 200, response.text
    value = response.json()
    assert value['run_status_counts'] == {'completed': 105, 'waiting_approval': 1}
    assert value['attention_runs']['total'] == 1
    assert value['attention_runs']['items'][0]['id'] == old.id
    assert value['recent_proof']['items'] == []
    assert value['recent_proof']['withheld'] == 10
    assert value['recent_proof']['has_more'] is True
    assert value['as_of']
    db_session.refresh(old)
    assert old.status == 'waiting_approval' and old.runner_token is None


def test_overview_is_owner_and_hub_scoped_and_excludes_connection_secrets(client, db_session):
    username, owner = _auth(client)
    other_username, other = _auth(client)
    hub = _project(client, owner)
    foreign = _project(client, other)
    now = datetime.now(timezone.utc)
    db_session.add_all([
        WorkJob(id=uuid4().hex, username=username, project_id=foreign['id'], goal='Corrupt cross-Hub link', status='blocked'),
        WorkJob(id=uuid4().hex, username=other_username, project_id=hub['id'], goal='Foreign owner', status='blocked'),
        WorkMission(id=uuid4().hex, username=username, project_id=hub['id'], title='Scheduled review',
                    objective='Owned objective', status='active', schedule_cron='0 9 * * *', next_run_at=now+timedelta(hours=2)),
        WorkMission(id=uuid4().hex, username=username, project_id=foreign['id'], title='Foreign Mission', objective='Foreign', status='active'),
        EditableArtifact(id=uuid4().hex, username=username, project_id=hub['id'], title='Owned memo', kind='memo', content='Private body'),
        EditableArtifact(id=uuid4().hex, username=username, project_id=foreign['id'], title='Foreign memo', kind='memo'),
        ConnectorInstallation(id=uuid4().hex, username=username, connector_id='github', status='connected',
                              secret_blob='NEVER-EXPOSE', metadata_json={'token':'NEVER-EXPOSE'}),
        ConnectorInstallation(id=uuid4().hex, username=other_username, connector_id='slack', status='connected'),
    ])
    db_session.commit()
    response = client.get('/api/v1/work/overview', headers=owner)
    assert response.status_code == 200, response.text
    value = response.json()
    assert value['run_status_counts'] == {}
    assert value['mission_status_counts'] == {'active': 1}
    assert value['upcoming_missions']['items'][0]['title'] == 'Scheduled review'
    assert value['recent_deliverables']['items'][0]['title'] == 'Owned memo'
    assert value['connections']['items'][0]['connector_id'] == 'github'
    assert 'NEVER-EXPOSE' not in response.text and 'Private body' not in response.text
    assert 'Foreign' not in response.text and 'secret_blob' not in response.text
    assert client.get('/work/overview').status_code == 401
    assert client.get(f'/work/overview?project_id={foreign["id"]}', headers=owner).status_code == 404
    scoped = client.get(f'/work/overview?project_id={hub["id"]}', headers=owner).json()
    assert scoped['project_id'] == hub['id']
    assert scoped['connections']['items'] == [], 'Account connections must not masquerade as Hub grants'


def test_overview_lists_are_bounded_and_next_evaluation_sorted(client, db_session):
    username, owner = _auth(client)
    hub = _project(client, owner)
    now = datetime.now(timezone.utc)
    for index in range(7):
        db_session.add(WorkMission(id=uuid4().hex, username=username, project_id=hub['id'],
                                  title=f'Schedule {index}', objective='Review', status='active',
                                  next_run_at=now+timedelta(hours=index)))
        db_session.add(WorkJob(id=uuid4().hex, username=username, project_id=hub['id'], goal='Inspect failure', status='blocked'))
    db_session.commit()
    value = client.get('/work/overview', headers=owner).json()
    assert value['attention_runs']['total'] == 7 and len(value['attention_runs']['items']) == 5
    assert value['attention_runs']['has_more'] is True
    second = client.get('/api/v1/work/overview?attention_offset=5', headers=owner).json()['attention_runs']
    assert second['offset'] == 5 and second['limit'] == 5 and len(second['items']) == 2
    assert second['has_more'] is False and second['total'] == 7
    assert not ({item['id'] for item in second['items']} & {item['id'] for item in value['attention_runs']['items']})
    for offset in (-1, 10001):
        assert client.get(f'/work/overview?attention_offset={offset}', headers=owner).status_code == 422
    assert client.get('/work/overview?attention_offset=10000', headers=owner).json()['attention_runs']['items'] == []
    assert value['upcoming_missions']['total'] == 7
    assert [item['title'] for item in value['upcoming_missions']['items']] == [f'Schedule {index}' for index in range(5)]


def test_overview_reuses_canonical_proof_gate_and_never_repairs_missing_evidence(client, db_session, monkeypatch):
    monkeypatch.setattr(work_core.planner, 'create', _verified_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    valid = completed_run(client, owner, hub)
    damaged = completed_run(client, owner, hub)
    job = db_session.get(WorkJob, damaged['id'])
    proof = deepcopy(job.proof_json)
    proof['steps'][0]['observation_ids'] = ['foreign-or-missing-observation']
    job.proof_json = proof
    db_session.commit()
    response = client.get('/api/v1/work/overview', headers=owner)
    assert response.status_code == 200, response.text
    receipts = response.json()['recent_proof']
    assert [item['id'] for item in receipts['items']] == [valid['id']]
    assert receipts['inspected'] == 2 and receipts['withheld'] == 1
    assert receipts['has_more'] is False
    db_session.refresh(job)
    assert job.status == 'completed' and job.proof_json == proof
