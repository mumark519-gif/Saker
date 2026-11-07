from types import SimpleNamespace

import pytest
from billing_support import grant_paid_code
from test_finance_api import _auth

from app.api import work
from app.models import Subscription, WorkAction, WorkSession


@pytest.mark.parametrize('prefix', ['', '/api/v1'])
@pytest.mark.parametrize('runtime_mode', ['public_http', 'interactive'])
def test_free_browser_admission_never_contacts_provider(client, db_session, monkeypatch, prefix, runtime_mode):
    _, headers = _auth(client)
    calls = []
    monkeypatch.setattr(work, 'fetch', lambda *args, **kwargs: calls.append('http'))
    monkeypatch.setattr(work.interactive_browser, 'execute', lambda *args, **kwargs: calls.append('interactive'))
    response = client.post(prefix + '/work/sessions', headers=headers,
                           json={'url': 'https://example.com', 'runtime_mode': runtime_mode})
    assert response.status_code == 403, response.text
    assert calls == []
    assert db_session.query(WorkSession).count() == 0
    assert db_session.query(WorkAction).count() == 0


@pytest.mark.parametrize('prefix', ['', '/api/v1'])
def test_browser_downgrade_blocks_execution_but_preserves_review(client, db_session, monkeypatch, prefix):
    username, headers = _auth(client)
    grant_paid_code(client, headers)
    page = SimpleNamespace(url='https://example.com', title='Owned', text='Fixture', forms=[],
                           status_code=200, truncated=False)
    monkeypatch.setattr(work, 'fetch', lambda *args, **kwargs: page)
    created = client.post(prefix + '/work/sessions', headers=headers,
                          json={'url': 'https://example.com'})
    assert created.status_code == 201, created.text
    session_id = created.json()['id']
    pending = WorkAction(id='approval', session_id=session_id, username=username, action_type='submit_form',
                         status='awaiting_approval', target_url='https://example.com', payload_json={})
    failed = WorkAction(id='retry', session_id=session_id, username=username, action_type='navigate',
                        status='failed', target_url='https://example.com', payload_json={})
    db_session.add_all([pending, failed])
    subscription = db_session.query(Subscription).first()
    subscription.status = 'past_due'  # Even a stale paid organization plan cannot authorize.
    db_session.commit()
    calls = []
    monkeypatch.setattr(work, 'fetch', lambda *args, **kwargs: calls.append('fetch'))
    monkeypatch.setattr(work, 'submit', lambda *args, **kwargs: calls.append('submit'))
    base = prefix + f'/work/sessions/{session_id}'
    for path, body in [('/actions', {'action_type': 'navigate', 'url': 'https://example.com/next'}),
                       ('/actions/approval/approve', None), ('/actions/retry/retry', None)]:
        response = client.post(base + path, headers=headers, json=body)
        assert response.status_code == 403, response.text
    assert calls == []
    db_session.refresh(pending)
    db_session.refresh(failed)
    assert pending.status == 'awaiting_approval'
    assert failed.status == 'failed'
    assert client.get(base, headers=headers).status_code == 200
    assert client.post(base + '/actions/approval/reject', headers=headers).status_code == 200
    assert client.delete(base, headers=headers).status_code == 204
