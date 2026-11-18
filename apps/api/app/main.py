from __future__ import annotations

import logging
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
    billing,
    debug,
    extensions,
    files,
    fleet,
    git,
    github,
    health,
    lsp,
    marketplace,
    preferences,
    projects,
    pty,
    uploads,
)

settings = get_settings()
setup_logging(settings.log_level)
logger = logging.getLogger("kernel")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info('{"event":"startup","app":"%s"}' % settings.app_name)
    yield
    logger.info('{"event":"shutdown"}')


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-CSRF-Token", "X-Verify-Token", "X-Reset-Token", "X-Request-Id"],
)


@app.middleware("http")
async def security_and_request_id(request: Request, call_next):
    rid = request.headers.get("X-Request-Id") or new_request_id()
    token = request_id_ctx.set(rid)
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
app.include_router(uploads.router)
app.include_router(ai.router)
app.include_router(agent.router)
app.include_router(fleet.router)
app.include_router(pty.router)
app.include_router(lsp.router)
app.include_router(debug.router)
app.include_router(extensions.router)
app.include_router(billing.router)
app.include_router(github.router)
app.include_router(marketplace.router)
app.include_router(automations.router)
app.include_router(preferences.router)
if hasattr(models, "McpServer"):
    from app.routers import mcp

    app.include_router(mcp.router)
