from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app.ai.registry import list_models
from app.config import get_settings
from app.db import SessionLocal
from app.services.sandbox import sandbox_status
from app.services.email import smtp_configured

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "service": get_settings().app_name}


@router.get("/ready")
def ready() -> dict:
    settings = get_settings()
    db_ok = False
    db_error = None
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            db_ok = True
    except Exception as exc:  # noqa: BLE001
        db_error = str(exc)

    models = list_models()
    any_model = any(m["configured"] for m in models)
    sandbox = sandbox_status()
    ready_flag = db_ok
    redis_ok = False
    redis_error = None
    try:
        import redis
        client = redis.from_url(settings.redis_url, socket_timeout=1)
        redis_ok = bool(client.ping())
    except Exception as exc:  # noqa: BLE001
        redis_error = str(exc)
    return {
        "ready": ready_flag,
        "database": {"ok": db_ok, "error": db_error},
        "redis": {"ok": redis_ok, "error": redis_error},
        "ai": {"any_provider_configured": any_model, "models": models},
        "sandbox": sandbox,
        "billing_provider": settings.billing_provider,
        "github_oauth_configured": bool(settings.github_client_id and settings.github_client_secret),
        "smtp_configured": smtp_configured(),
        "node_dap_configured": bool(settings.node_dap_command),
    }
