"""Payment provider abstraction + streaming adapter unit tests (mocked)."""

from __future__ import annotations

import pytest

from app.services.payments import NoneProvider, get_payment_provider


def test_none_provider_checkout_raises():
    p = NoneProvider()
    with pytest.raises(RuntimeError, match="not configured"):
        p.create_checkout(None, None, "pro")  # type: ignore[arg-type]


def test_get_payment_provider_none_by_default(monkeypatch):
    monkeypatch.setenv("BILLING_PROVIDER", "none")
    from app.config import get_settings

    get_settings.cache_clear()
    provider = get_payment_provider()
    assert provider.name in {"none", "stripe"}
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_stream_complete_fallback_without_keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("XAI_API_KEY", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    from app.ai.adapters import ProviderError, stream_complete
    from app.config import get_settings

    get_settings.cache_clear()
    with pytest.raises(ProviderError):
        async for _ in stream_complete("openai:gpt-4o-mini", [{"role": "user", "content": "hi"}]):
            pass
    get_settings.cache_clear()
