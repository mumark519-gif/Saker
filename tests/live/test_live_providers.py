"""Live provider / Stripe / GitHub E2E — skipped unless credentials are present."""

from __future__ import annotations

import pytest
import os

from app.config import get_settings

pytestmark = pytest.mark.live


def _settings():
    get_settings.cache_clear()
    return get_settings()


def _has_openai() -> bool:
    return bool(_settings().openai_api_key)


def _has_anthropic() -> bool:
    return bool(_settings().anthropic_api_key)


def _has_xai() -> bool:
    return bool(_settings().xai_api_key)


def _has_google() -> bool:
    return bool(getattr(_settings(), "google_api_key", "") or "")


def _has_stripe() -> bool:
    s = _settings()
    return bool(s.stripe_secret_key and s.stripe_price_pro and s.billing_provider == "stripe")


def _has_github() -> bool:
    s = _settings()
    return bool(s.github_client_id and s.github_client_secret)


def _live_enabled() -> bool:
    return os.getenv("RUN_LIVE_PROVIDER_TESTS", "").lower() in {"1", "true", "yes"}


live_skip = pytest.mark.skipif(not _live_enabled(), reason="Set RUN_LIVE_PROVIDER_TESTS=1 for live external-provider tests")


@live_skip


@pytest.mark.asyncio
@pytest.mark.skipif(not _has_openai(), reason="OPENAI_API_KEY unset")
async def test_live_openai_stream():
    from app.ai.adapters import stream_complete
    from app.ai.registry import list_models

    chunks: list[str] = []
    ids = [m["id"] for m in list_models() if m["id"].startswith("openai:gpt-6") and m.get("configured")]
    assert ids
    async for c in stream_complete(ids[0], [{"role": "user", "content": "Say hi in 3 words."}]):
        chunks.append(c)
    assert "".join(chunks).strip()


@pytest.mark.asyncio
@pytest.mark.skipif(not _has_anthropic(), reason="ANTHROPIC_API_KEY unset")
@live_skip
async def test_live_anthropic_stream():
    from app.ai.adapters import stream_complete
    from app.ai.registry import list_models

    anthropic_ids = [m["id"] for m in list_models() if m["id"].startswith("anthropic:") and m.get("configured")]
    assert anthropic_ids, "no configured anthropic models"
    mid = anthropic_ids[0]
    chunks: list[str] = []
    async for c in stream_complete(mid, [{"role": "user", "content": "Say hi in 3 words."}]):
        chunks.append(c)
    assert "".join(chunks).strip()


@pytest.mark.asyncio
@pytest.mark.skipif(not _has_xai(), reason="XAI_API_KEY unset")
@live_skip
async def test_live_xai_stream():
    from app.ai.adapters import stream_complete
    from app.ai.registry import list_models

    ids = [m["id"] for m in list_models() if m["id"].startswith("xai:") and m.get("configured")]
    assert ids
    chunks: list[str] = []
    async for c in stream_complete(ids[0], [{"role": "user", "content": "Say hi in 3 words."}]):
        chunks.append(c)
    assert "".join(chunks).strip()


@pytest.mark.asyncio
@pytest.mark.skipif(not _has_google(), reason="GOOGLE_API_KEY unset")
@live_skip
async def test_live_google_stream():
    from app.ai.adapters import stream_complete
    from app.ai.registry import list_models

    ids = [m["id"] for m in list_models() if m["id"].startswith("google:") and m.get("configured")]
    assert ids
    chunks: list[str] = []
    async for c in stream_complete(ids[0], [{"role": "user", "content": "Say hi in 3 words."}]):
        chunks.append(c)
    assert "".join(chunks).strip()


@pytest.mark.skipif(not _has_stripe(), reason="Stripe not configured")
@live_skip
def test_live_stripe_checkout_session_shape(auth_client):
    res = auth_client.post("/api/billing/checkout", json={"plan": "pro"})
    assert res.status_code == 200
    body = res.json()
    assert body.get("checkout_url") or body.get("session_id")


@pytest.mark.skipif(not _has_github(), reason="GitHub OAuth unset")
@live_skip
def test_live_github_connect_url(auth_client):
    res = auth_client.get("/api/github/connect")
    assert res.status_code == 200
    assert "github.com/login/oauth/authorize" in res.json()["authorize_url"]
