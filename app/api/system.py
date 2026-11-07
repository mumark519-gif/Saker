from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from alembic.script import ScriptDirectory
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from redis import Redis
from sqlalchemy import text

from app.core.settings import settings
from app.database import engine
from app.services.ai.ai_gateway import available_providers

router = APIRouter(prefix="/system", tags=["system"])


def _database_ok() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@lru_cache(maxsize=1)
def _schema_head() -> str | None:
    try:
        migrations = Path(__file__).resolve().parents[2] / "migrations"
        return ScriptDirectory(str(migrations)).get_current_head()
    except Exception:
        return None


def _schema_revision() -> str | None:
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    except Exception:
        return None


def _redis_ok() -> bool:
    if settings.env != "production":
        return True
    if not settings.rate_limit_redis_url:
        return False
    try:
        with Redis.from_url(settings.rate_limit_redis_url, socket_connect_timeout=2, socket_timeout=2) as client:
            return bool(client.ping())
    except Exception:
        return False


@router.get("/health")
def health():
    """Liveness endpoint: process is running."""
    return {"status": "ok", "service": settings.app_name, "environment": settings.env}


@router.get("/ready")
def readiness():
    """Readiness endpoint for load balancers and container orchestration."""
    db_ok = _database_ok()
    expected_revision = _schema_head() if db_ok else None
    current_revision = _schema_revision() if db_ok else None
    schema_ok = bool(expected_revision and current_revision == expected_revision)
    redis_ok = _redis_ok()
    providers = available_providers()
    ready = db_ok and schema_ok and redis_ok
    payload = {
        "status": "ready" if ready else "not_ready",
        "database": "ok" if db_ok else "error",
        "schema": "current" if schema_ok else "outdated_or_unavailable",
        "schema_revision": current_revision,
        "schema_expected": expected_revision,
        "redis": "ok" if redis_ok else "error",
        "providers": providers,
        "provider_configured": bool(providers),
    }
    return JSONResponse(status_code=200 if ready else 503, content=payload)


@router.get("/providers")
def providers():
    return {"providers": available_providers(), "default": settings.default_provider}
