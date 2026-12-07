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
    from auth_support import _auth
    username, headers = _auth(client)
    grant_paid_code(client, headers)
    return username, headers


def reach_limit(monkeypatch, window="session"):
    """Make Saker Code's shared billing report that this person reached a usage limit."""
    from app.enterprise.billing import shared

    message = "You've reached your 5-hour limit. It resets at 8:00 PM UTC." if window == "session" else \
        "You've reached your weekly limit. It resets on Monday at 9:00 AM UTC."
    monkeypatch.setattr(shared, "entitlement", lambda db, username, fresh=False: {
        "plan": "pro", "usage": {"blocked": window, "message": message}})


def limit_resets(monkeypatch):
    """The 5-hour window has passed: no limit reached any more."""
    from app.enterprise.billing import shared

    monkeypatch.setattr(shared, "entitlement", lambda db, username, fresh=False: None)
