from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.logging_setup import new_request_id, request_id_ctx, setup_logging
from app import models
from app.routers import (
    agent,
    ai,
    auth,
    automations,
    bridge,
    billing,
    debug,
    environments,
    extensions,
    files,
    fleet,
    git,
    github,
    health,
    internal,
    lsp,
    marketplace,
    preferences,
    provider_keys,
    projects,
    pty,
    reviews,
    uploads,
    organizations,
    scim,
)

settings = get_settings()

if settings.sentry_dsn:
    # Error reports only: no request bodies or personal data, no performance tracing.
    import sentry_sdk

    sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.app_env, send_default_pii=False,
                    traces_sample_rate=0.0)
setup_logging(settings.log_level)
logger = logging.getLogger("saker")

_MEMORY_RATE_BUCKETS: dict[tuple[str, str], list[float]] = {}


def _redis_rate_limit(key: str, limit: int, window_seconds: int) -> bool:
    if not settings.redis_url:
        return True
    try:
        import redis

        client = redis.from_url(settings.redis_url, socket_timeout=1)
        count = client.incr(key)
        if count == 1:
            client.expire(key, window_seconds)
        return count <= limit
    except Exception:
        now = time.monotonic()
        bucket_key = ("rate", key)
        bucket = [t for t in _MEMORY_RATE_BUCKETS.get(bucket_key, []) if now - t < window_seconds]
        bucket.append(now)
        _MEMORY_RATE_BUCKETS[bucket_key] = bucket[-limit - 1 :]
        return len(bucket) <= limit


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info('{"event":"startup","app":"%s"}' % settings.app_name)
    production_errors = settings.validate_production()
    if production_errors:
        raise RuntimeError("Production configuration invalid: " + "; ".join(production_errors))
    yield
    logger.info('{"event":"shutdown"}')


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-CSRF-Token", "X-Verify-Token", "X-Reset-Token", "X-Request-Id", "X-Session-Token"],
)


@app.middleware("http")
async def security_and_request_id(request: Request, call_next):
    rid = request.headers.get("X-Request-Id") or new_request_id()
    token = request_id_ctx.set(rid)
    client_ip = request.client.host if request.client else "unknown"
    path = request.url.path
    if path in {"/api/auth/login", "/api/auth/register", "/api/auth/password-reset/request", "/api/auth/handoff"}:
        limit_key = f"saker:rate:auth:{client_ip}:{path}"
        if not _redis_rate_limit(limit_key, settings.rate_limit_auth_per_minute, 60):
            request_id_ctx.reset(token)
            return Response(
                content='{"detail":"Rate limit exceeded"}',
                status_code=429,
                media_type="application/json",
                headers={"Retry-After": "60", "X-Request-Id": rid},
            )
    try:
        response: Response = await call_next(request)
    finally:
        request_id_ctx.reset(token)
    response.headers["X-Request-Id"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(files.router)
app.include_router(git.router)
app.include_router(reviews.router)
app.include_router(uploads.router)
app.include_router(ai.router)
app.include_router(agent.router)
app.include_router(fleet.router)
app.include_router(pty.router)
app.include_router(lsp.router)
app.include_router(debug.router)
app.include_router(extensions.router)
app.include_router(billing.router)
app.include_router(internal.router)
app.include_router(github.router)
app.include_router(marketplace.router)
app.include_router(automations.router)
app.include_router(preferences.router)
app.include_router(environments.router)
app.include_router(provider_keys.router)
app.include_router(organizations.router)
app.include_router(scim.router)
app.include_router(bridge.router)
if hasattr(models, "McpServer"):
    from app.routers import mcp

    app.include_router(mcp.router)
