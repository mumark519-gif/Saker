"""Pytest configuration and fixtures for Saker tests."""
import os
import tempfile
from pathlib import Path

import pytest

# Set test environment BEFORE any app imports
# CRITICAL: Override .env settings for testing
os.environ["APP_ENV"] = "testing"
os.environ["SECRET_KEY"] = "test-secret-key-for-testing-only"
_test_base = Path(__file__).resolve().parents[1] / ".test-tmp"
_test_base.mkdir(parents=True, exist_ok=True)
# Child-process recovery tests must see the same SQLite file. The system temp
# directory can be readable by pytest but inaccessible to its sandboxed child.
_test_root = Path(tempfile.mkdtemp(prefix="falcon-tests-", dir=_test_base))
test_db_path = (_test_root / "falcon.db").as_posix()
os.environ["DATABASE_URL"] = f"sqlite:///{test_db_path}"
os.environ["CORS_ORIGINS"] = "*"
os.environ["FILE_STORAGE_BACKEND"] = "local"
os.environ["FILE_STORAGE_PATH"] = str(_test_root / "uploads")
os.environ["FALCON_VECTOR_PATH"] = str(_test_root / "chroma")
os.environ["AI_PROVIDER"] = "falcon"
os.environ["FALCON_MODEL_BACKEND"] = "core"
os.environ["FALCON_INLINE_TASK_EXECUTION"] = "true"
os.environ["FALCON_CODE_EXECUTION_ENABLED"] = "true"
os.environ["FALCON_CODE_EXECUTION_BACKEND"] = "local_test"
# Tests use injected doubles, never developer credentials from .env.
for _name in (
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "KIMI_API_KEY", "GOOGLE_API_KEY",
    "TAVILY_API_KEY", "OPENAI_COMPATIBLE_API_KEY", "FALCON_INFERENCE_KEY",
    "FALCON_GITHUB_TOKEN", "GITHUB_TOKEN", "ALPHA_VANTAGE_API_KEY", "ALPE_API_KEY",
    "SMTP_PASSWORD", "SMTP_HOST",
):
    os.environ[_name] = ""


def pytest_configure(config):
    """Keep default fixture files alongside this run's isolated database.

    The shared Windows pytest temp root can be inaccessible to sandboxed
    workers. Each session already has a unique workspace directory, so pytest
    can safely manage a dedicated child without touching another run's files.
    An explicit operator --basetemp selection remains authoritative.
    """
    if config.option.basetemp is None:
        config.option.basetemp = str(_test_root / "pytest")


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    """Initialize test database with schema BEFORE any tests run."""
    # Import AFTER environment is set
    from app.database import Base, engine
    
    # Drop existing tables if they exist
    Base.metadata.drop_all(bind=engine)
    
    # Create all tables fresh
    Base.metadata.create_all(bind=engine)
    
    # Verify tables were created
    from sqlalchemy import inspect
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    print(f"\n[SETUP] Created tables: {tables}")
    
    yield
    
    # Optional: cleanup after all tests
    # Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def clean_test_state(setup_test_db):
    """Every test owns its data, independent of collection order."""
    from app.database import Base, engine
    from app.main import _rate_windows
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    _rate_windows.clear()


@pytest.fixture(autouse=True)
def passing_outcome_reviewer(monkeypatch):
    """Tests don't call a real model. The reviewer passes unless a test overrides it."""
    from app.services import work_core

    verdict = '{"meets_request": true, "missing": [], "summary": "Done as asked."}'
    monkeypatch.setattr(work_core, "_review_generate", lambda db, job, prompt: (verdict, None))
    # Thinking first is one extra model call; tests that count model calls opt in explicitly.
    monkeypatch.setattr(work_core, "_think_first", lambda db, job: None)


@pytest.fixture
def test_user():
    """Standard test user data."""
    return {
        "username": "pytestuser",
        "password": "testpassword",
        "email": "test@example.com"
    }


@pytest.fixture
def client():
    """Provide FastAPI TestClient with test database."""
    from starlette.testclient import TestClient

    from app.main import app
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def registered_user(client, test_user):
    response = client.post("/register", json=test_user)
    assert response.status_code == 200, response.text
    return test_user


@pytest.fixture
def db_session():
    """Provide a clean database session for each test."""
    from app.database import Base, SessionLocal, engine
    
    # Ensure tables exist
    Base.metadata.create_all(bind=engine)
    
    session = SessionLocal()
    yield session
    session.close()
    
    # State is cleared before the next test, never in another fixture's teardown.
