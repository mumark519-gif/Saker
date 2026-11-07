import pytest
from test_finance_api import _auth

from app.api.billing import apply_stripe_event
from app.enterprise.billing.service import effective_plan, feature_allowed
from app.models import CodeProposal, Membership, Organization, Subscription


@pytest.mark.parametrize('plan', ['free', 'pro', 'max', 'business', 'enterprise'])
def test_feature_matrix_is_explicit(plan):
    assert feature_allowed(plan, 'chat')
    assert feature_allowed(plan, 'code') == (plan != 'free')
    assert feature_allowed(plan, 'work') == (plan != 'free')
    assert feature_allowed(plan, 'enterprise_controls') == (plan == 'enterprise')
    assert not feature_allowed(plan, 'unknown_capability')


@pytest.mark.parametrize('plan', ['', 'typo', 'unlimited', None])
def test_unknown_plan_never_grants_access(plan):
    assert not feature_allowed(plan, 'code')
    assert not feature_allowed(plan, 'chat')


@pytest.mark.parametrize('prefix', ['', '/api/v1'])
def test_code_mutation_paid_boundary_and_downgrade_history(client, db_session, prefix):
    username, headers = _auth(client)
    project = client.post('/projects', headers=headers, json={'name': 'Paid boundary'}).json()['id']
    org_id = client.get('/commercial/organization', headers=headers).json()['id']
    base = f'{prefix}/code/projects/{project}'
    payload = {'title': 'Explicit edit', 'base_revision': 0,
               'changes': [{'operation': 'create', 'path': 'main.py', 'content': 'answer = 1\n'}]}
    assert client.get(base + '/tree', headers=headers).status_code == 200
    for path, body in [('/proposals', payload), ('/execute', {'argv': ['python', 'main.py'], 'confirmed': True}),
                       ('/import/github', {'repository': 'owner/repository'})]:
        response = client.post(base + path, headers=headers, json=body)
        assert response.status_code == 403, response.text
    assert db_session.query(CodeProposal).count() == 0
    assert effective_plan(db_session, username) == 'free'
    event = {'type': 'customer.subscription.updated', 'data': {'object': {
        'id': 'test-subscription', 'status': 'active', 'metadata': {'organization_id': org_id, 'plan': 'max'}}}}
    assert apply_stripe_event(db_session, event)
    db_session.commit()
    assert effective_plan(db_session, username) == 'max'
    created = client.post(base + '/proposals', headers=headers, json=payload)
    assert created.status_code == 200, created.text
    proposal_id = created.json()['id']
    event['data']['object']['status'] = 'past_due'
    assert apply_stripe_event(db_session, event)
    db_session.commit()
    assert client.post(base + f'/proposals/{proposal_id}/accept', headers=headers,
                       json={'expected_revision': 0}).status_code == 403
    assert client.get(base + f'/proposals/{proposal_id}', headers=headers).status_code == 200
    assert client.post(base + f'/proposals/{proposal_id}/reject', headers=headers).status_code == 200


def test_entitlement_resolution_is_membership_scoped_and_fail_closed(db_session):
    assert effective_plan(db_session, 'missing') == 'free'
    db_session.add_all([Organization(id='one', name='One', owner_username='owner', plan='pro'),
                        Organization(id='two', name='Two', owner_username='other', plan='enterprise')])
    db_session.flush()
    db_session.add_all([Membership(organization_id='one', username='owner'),
                        Subscription(organization_id='one', plan='free', status='active'),
                        Subscription(organization_id='two', plan='enterprise', status='active')])
    db_session.commit()
    assert effective_plan(db_session, 'owner') == 'free'  # Unsynchronized records deny access.
    assert effective_plan(db_session, 'owner', 'two') == 'free'


@pytest.mark.parametrize('status', ['active', 'trialing', 'past_due', 'unpaid', 'incomplete', 'cancelled', 'unknown'])
def test_subscription_status_is_checked_even_when_organization_still_says_paid(db_session, status):
    db_session.add(Organization(id='paid', name='Paid', owner_username='owner', plan='pro'))
    db_session.flush()
    db_session.add_all([Membership(organization_id='paid', username='owner'),
                        Subscription(organization_id='paid', plan='pro', status=status)])
    db_session.commit()
    assert effective_plan(db_session, 'owner') == ('pro' if status in {'active', 'trialing'} else 'free')


def test_default_workspace_does_not_borrow_a_later_paid_membership(db_session):
    db_session.add_all([Organization(id='first', name='First', owner_username='owner', plan='free'),
                        Organization(id='later', name='Later', owner_username='owner', plan='max')])
    db_session.flush()
    db_session.add(Membership(organization_id='first', username='owner'))
    db_session.flush()
    db_session.add_all([Membership(organization_id='later', username='owner'),
                        Subscription(organization_id='first', plan='free', status='active'),
                        Subscription(organization_id='later', plan='max', status='active')])
    db_session.commit()
    assert effective_plan(db_session, 'owner') == 'free'
    assert effective_plan(db_session, 'owner', 'later') == 'max'
    db_session.add(Subscription(organization_id='later', plan='max', status='unpaid'))
    db_session.commit()
    assert effective_plan(db_session, 'owner', 'later') == 'free'
