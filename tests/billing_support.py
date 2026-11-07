"""Explicit persisted paid setup for execution tests; never a production bypass."""
from app.database import SessionLocal
from app.models import Organization, Subscription


def grant_paid_code(client, headers):
    response = client.get('/commercial/organization', headers=headers)
    assert response.status_code == 200, response.text
    organization_id = response.json()['id']
    with SessionLocal() as db:
        organization = db.get(Organization, organization_id)
        subscription = (db.query(Subscription).filter_by(organization_id=organization_id)
                        .order_by(Subscription.id.desc()).first())
        organization.plan = 'pro'
        subscription.plan = 'pro'
        subscription.status = 'active'
        db.commit()


def paid_auth(client):
    """Explicit opt-in for execution regressions; ordinary registration is Free."""
    from test_finance_api import _auth
    username, headers = _auth(client)
    grant_paid_code(client, headers)
    return username, headers
