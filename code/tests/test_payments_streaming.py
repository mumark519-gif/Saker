"""Payment provider abstraction + streaming adapter unit tests (mocked)."""

from __future__ import annotations

import pytest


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
