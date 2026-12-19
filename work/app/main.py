import logging
import os
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app.api.admin import router as admin_router
from app.api.agents import router as agents_router
from app.api.artifacts import router as artifacts_router
from app.api.auth import router as auth_router
from app.api.auth_security import router as auth_security_router
from app.api.automations import router as automations_router
from app.api.billing import router as billing_router
from app.api.browser import router as browser_router
from app.api.capabilities import router as capabilities_router
from app.api.care import router as care_router
from app.api.chat import router as chat_router
from app.api.commercial import router as commercial_router
from app.api.documents import router as document_router
from app.api.evaluation import router as evaluation_router
from app.api.help import router as help_router
from app.api.intelligence import router as intelligence_router
from app.api.internal_memory import router as internal_memory_router
from app.api.internal_notify import router as internal_notify_router
from app.api.memory import router as memory_router
from app.api.models import router as models_router
from app.api.multimodal import router as multimodal_router
from app.api.notifications import router as notifications_router
from app.api.pages import router as pages_router
from app.api.platform_search import router as platform_search_router
from app.api.plugins import router as plugins_router
from app.api.preferences import router as preferences_router
from app.api.projects import router as projects_router
from app.api.push import phone_router
from app.api.push import router as push_router
from app.api.research import router as research_router
from app.api.security import router as security_router
from app.api.system import router as system_router
from app.api.tasks import router as tasks_router
from app.api.v1 import router as v1_router
from app.api.work import router as work_router
from app.core.exceptions import (
    FalconException,
    falcon_exception_handler,
)
from app.core.middleware import log_requests
from app.core.settings import settings, validate_production_settings
from app.database import engine
from app.models import Base
from app.services.rate_limit import MemoryRateLimiter, build_rate_limiter, client_identity

validate_production_settings(settings)

if os.getenv("SENTRY_DSN"):
    # Error reports only: no request bodies or personal data, no performance tracing.
    import sentry_sdk

    sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], environment=settings.env, send_default_pii=False,
                    traces_sample_rate=0.0)


# httpx logs every request's full address at INFO; addresses can carry keys and email addresses.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
)

_rate_limiter = build_rate_limiter(
    env=settings.env,
    redis_url=settings.rate_limit_redis_url,
)
# Backward-compatible test reset hook. Production never uses this mapping.
_rate_windows = _rate_limiter.windows if isinstance(_rate_limiter, MemoryRateLimiter) else {}
_fallback_rate_limiter = MemoryRateLimiter()


def rate_limit_class(path: str) -> str:
    """Classify public and internally normalized paths consistently."""
    for prefix in ("/api", "/v1"):
        if path == prefix:
            path = "/"
        elif path.startswith(prefix + "/"):
            path = path[len(prefix):]
    if path.startswith("/work/mission-hooks/"):
        return "webhook"
    if path in {
        "/login", "/register", "/account/request-password-reset",
        "/account/resend-verification", "/account/verify-email", "/account/mfa/login",
        "/account/handoff/exchange", "/account/email-code", "/account/email-code/verify",
    }:
        return "auth"
    return "general"


@app.middleware("http")
async def request_rate_limit(request, call_next):
    path = request.scope.get("path", "")
    if path in {"/system/health", "/system/ready", "/api/system/health", "/api/system/ready"}:
        return await call_next(request)
    client = client_identity(request, settings.trusted_proxy_hops)
    window = max(1, settings.rate_limit_window_seconds)
    bucket_kind = rate_limit_class(path)
    limit = max(
        1,
        settings.rate_limit_auth_requests if bucket_kind != "general" else settings.rate_limit_requests,
    )
    bucket = f"{bucket_kind}:{client}"
    try:
        decision = await _rate_limiter.check(bucket, limit, window)
    except Exception:
        if settings.env == "production":
            return JSONResponse(
                status_code=503,
                content={"detail": "Request protection is temporarily unavailable."},
                headers={"Retry-After": "5"},
            )
        decision = await _fallback_rate_limiter.check(bucket, limit, window)
    if not decision.allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": "Saker is busy right now. Try again in a moment."},
            headers={
                "Retry-After": str(decision.retry_after),
                "X-RateLimit-Limit": str(decision.limit),
                "X-RateLimit-Remaining": "0",
            },
        )
    response = await call_next(request)
    response.headers["X-RateLimit-Limit"] = str(decision.limit)
    response.headers["X-RateLimit-Remaining"] = str(decision.remaining)
    return response


_cors_origins = (
    ["*"]
    if settings.cors_origins.strip() == "*"
    else [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class _ApiPrefixForSockets:
    """The /api prefix is normalized by an HTTP middleware, which never sees WebSockets: do the same for them
    (the live browser connects at /api/v1/.../browser/live)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":
            path = scope.get("path", "")
            if path.startswith("/api/"):
                scope = {**scope, "path": path[4:], "raw_path": path[4:].encode()}
        await self.app(scope, receive, send)


app.add_middleware(_ApiPrefixForSockets)


@app.middleware("http")
async def product_boundary(request, call_next):
    """Keep internal route names private while supporting the public /api surface.

    The browser uses /api/* in both development and production. Internally Saker
    keeps the existing route modules stable, so the public prefix is normalized
    here instead of duplicating every router.
    """
    path = request.scope.get("path", "")
    if path == "/api":
        request.scope["path"] = "/"
    elif path.startswith("/api/"):
        request.scope["path"] = path[4:]

    request_id = request.headers.get("x-request-id") or uuid4().hex
    response: Response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    if "/public/pages/" in path:
        # Artifact pages show inside Saker's own preview panel; their CSP sandbox keeps them away from the app.
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
    else:
        response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.env == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.add_exception_handler(
    FalconException,
    falcon_exception_handler,
)


app.middleware("http")(log_requests)


app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(document_router)
app.include_router(memory_router)
app.include_router(system_router)
app.include_router(intelligence_router)
app.include_router(agents_router)
app.include_router(research_router)
app.include_router(capabilities_router)
app.include_router(security_router)
app.include_router(evaluation_router)
app.include_router(plugins_router)
app.include_router(multimodal_router)
app.include_router(commercial_router)
app.include_router(projects_router)
app.include_router(tasks_router)
app.include_router(admin_router)
app.include_router(billing_router)
app.include_router(auth_security_router)
app.include_router(artifacts_router)
app.include_router(pages_router)
app.include_router(v1_router)
app.include_router(automations_router)
app.include_router(models_router)
app.include_router(phone_router)
app.include_router(push_router)
app.include_router(notifications_router)
app.include_router(help_router)
app.include_router(browser_router)
app.include_router(care_router)
app.include_router(work_router)
app.include_router(internal_memory_router)
app.include_router(internal_notify_router)
app.include_router(platform_search_router)
app.include_router(preferences_router)


if settings.env in {"development", "testing"}:
    Base.metadata.create_all(bind=engine)


@app.get("/")
def root():
    return {"message": "Welcome to Saker!"}
