from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps" / "api"
sys.path.insert(0, str(API))

TEST_DB = ROOT / "data" / "test_saker.db"
TEST_DB.parent.mkdir(parents=True, exist_ok=True)
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ.setdefault("APP_SECRET_KEY", "test-secret-key-not-for-prod")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("BILLING_PROVIDER", "none")
os.environ.setdefault("SANDBOX_ENABLED", "true")
os.environ.setdefault("WORKSPACE_ROOT", str(ROOT / "data" / "workspaces-test"))
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

import app.db as db_mod  # noqa: E402
from app.db import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app import models  # noqa: F401,E402

# Force the application DB module onto the shared test database file.
db_mod.engine = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False})
db_mod.SessionLocal = sessionmaker(bind=db_mod.engine, autoflush=False, autocommit=False)


@event.listens_for(db_mod.engine, "connect")
def set_sqlite_pragma(dbapi_connection, _connection_record):  # noqa: ANN001
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


Base.metadata.drop_all(bind=db_mod.engine)
Base.metadata.create_all(bind=db_mod.engine)


@pytest.fixture(autouse=True)
def clean_db():
    with db_mod.engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    # Each test starts with a fresh sign-in rate limit (the limiter itself is tested separately).
    from app import main as app_main

    app_main._MEMORY_RATE_BUCKETS.clear()
    yield


@pytest.fixture()
def client():
    def _override():
        db = db_mod.SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def auth_client(client):
    email = f"tester-{uuid.uuid4().hex[:10]}@example.com"
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": "password123", "name": "Tester"},
    )
    assert res.status_code == 200, res.text
    csrf = res.headers.get("X-CSRF-Token")
    assert csrf
    client.headers.update({"X-CSRF-Token": csrf})
    return client
