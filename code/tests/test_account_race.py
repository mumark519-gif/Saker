"""Two requests creating the same Saker Code account at once.

Saker Work asks for a person's plan and reports their usage as soon as they sign in, and a sign-in handed over from
Work can create the Code account too. When two of these land together, the second insert hits the unique email index.
That used to fail the request with a 500 (and Work then treated the person as having no plan). Now the request that
loses the race uses the account the other one made.
"""
from __future__ import annotations

import importlib.util
import uuid

from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.db as db_mod
from app.config import get_settings
from app.db import SessionLocal
from app.models import PlanTier, User
from app.routers import internal
from app.services import handoff

TOKEN = "race-test-token"
H = {"X-Saker-Internal-Token": TOKEN}


def _insert_elsewhere(email: str, plan: PlanTier = PlanTier.free) -> None:
    """Commit an account from another connection, as a request running alongside would."""
    with db_mod.engine.begin() as conn:
        conn.execute(
            User.__table__.insert().values(
                id=uuid.uuid4(), email=email, name="other", password_hash="x", email_verified=True,
                plan=plan,
            )
        )


def _lose_the_race(monkeypatch, email: str, plan: PlanTier = PlanTier.free) -> None:
    """The first lookup sees no account; another request commits one just before this one inserts."""
    real = internal._find
    calls = {"n": 0}

    def find(db, clean):
        calls["n"] += 1
        if calls["n"] == 1:
            _insert_elsewhere(clean, plan)
            return None
        return real(db, clean)

    monkeypatch.setattr(internal, "_find", find)


def test_entitlements_uses_the_account_another_request_just_made(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", TOKEN)
    _lose_the_race(monkeypatch, "racer@example.com", PlanTier.pro)
    res = client.get("/api/internal/entitlements", params={"email": "Racer@example.com"}, headers=H)
    assert res.status_code == 200, res.text
    assert res.json()["plan"] == "pro"
    with SessionLocal() as db:
        assert db.query(User).filter(User.email == "racer@example.com").count() == 1


def test_usage_report_survives_the_same_race(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", TOKEN)
    _lose_the_race(monkeypatch, "usage-racer@example.com")
    res = client.post(
        "/api/internal/usage",
        json={"email": "usage-racer@example.com", "cost_usd": 0.01, "idempotency_key": "race-key-1"},
        headers=H,
    )
    assert res.status_code == 200, res.text
    assert "usage" in res.json()


def test_lookup_finds_older_accounts_saved_with_capitals(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", TOKEN)
    with SessionLocal() as db:
        db.add(User(email="Mixed.Case@example.com", password_hash="x", name="M", email_verified=True,
                    plan=PlanTier.max))
        db.commit()
    res = client.get("/api/internal/entitlements", params={"email": "mixed.case@example.com"}, headers=H)
    assert res.json()["plan"] == "max"
    with SessionLocal() as db:
        assert db.query(User).count() == 1


def test_handoff_uses_the_account_work_just_made(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "saker_internal_token", TOKEN)
    monkeypatch.setattr(get_settings(), "saker_work_url", "https://work.example.test")
    email = "handoff-racer@example.com"

    fired = {"done": False}

    def before_flush(session, _ctx, _instances):
        if not fired["done"] and any(isinstance(o, User) and o.email == email for o in session.new):
            fired["done"] = True
            _insert_elsewhere(email)

    event.listen(Session, "before_flush", before_flush)
    try:
        token = handoff.issue(TOKEN, audience="saker-code", email=email, name="Racer")
        res = client.post("/api/auth/handoff", json={"token": token})
    finally:
        event.remove(Session, "before_flush", before_flush)
    assert fired["done"]
    assert res.status_code == 200, res.text
    assert res.json()["email"] == email
    assert client.get("/api/auth/me").json()["email"] == email
    with SessionLocal() as db:
        assert db.query(User).filter(User.email == email).count() == 1


def test_production_engine_keeps_query_values_out_of_errors():
    src = importlib.util.find_spec("app.db").origin
    with open(src, encoding="utf-8") as fh:
        text = fh.read()
    assert 'hide_parameters=not _DATABASE_URL.startswith("sqlite")' in text

    # What hide_parameters does to a failing statement's message.
    eng = create_engine("sqlite://", hide_parameters=True)
    with eng.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE t (email TEXT UNIQUE)")
        conn.exec_driver_sql("INSERT INTO t VALUES ('secret@example.com')")
    try:
        with eng.begin() as conn:
            conn.exec_driver_sql("INSERT INTO t VALUES (?)", ("secret@example.com",))
    except IntegrityError as exc:
        assert "secret@example.com" not in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected a unique violation")
