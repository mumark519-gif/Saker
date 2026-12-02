import dataclasses

import httpx

from app.core.settings import settings
from app.database import SessionLocal
from app.enterprise.billing import shared
from app.enterprise.billing.service import effective_plan
from app.models import User


def _configure(monkeypatch, url, token):
    monkeypatch.setattr(shared, "settings", dataclasses.replace(settings, saker_billing_api_url=url, saker_internal_token=token))


def _user(db, username, email, verified=1):
    db.add(User(username=username, email=email, password="x", email_verified=verified))
    db.commit()


def test_shared_plan_used_when_configured(monkeypatch):
    _configure(monkeypatch, "http://code-api:8000", "tok")
    shared._cache.clear()
    seen = {}

    def fake_get(url, params, headers, timeout):
        seen.update(url=url, email=params["email"], token=headers["X-Saker-Internal-Token"])
        return httpx.Response(200, json={"plan": "team"}, request=httpx.Request("GET", url))

    monkeypatch.setattr(shared.httpx, "get", fake_get)
    with SessionLocal() as db:
        _user(db, "shared-plan-user", "Shared@Example.com")
        assert effective_plan(db, "shared-plan-user") == "business"
    assert seen == {"url": "http://code-api:8000/api/internal/entitlements", "email": "shared@example.com", "token": "tok"}


def test_unverified_email_and_failures_fall_back(monkeypatch):
    _configure(monkeypatch, "http://code-api:8000", "tok")
    shared._cache.clear()

    def boom(*_a, **_k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(shared.httpx, "get", boom)
    with SessionLocal() as db:
        _user(db, "shared-unverified", "unverified@example.com", verified=0)
        _user(db, "shared-outage", "outage@example.com")
        assert effective_plan(db, "shared-unverified") == "free"
        assert effective_plan(db, "shared-outage") == "free"


def test_disabled_by_default(monkeypatch):
    _configure(monkeypatch, None, None)
    with SessionLocal() as db:
        assert shared.shared_plan(db, "anyone") is None
