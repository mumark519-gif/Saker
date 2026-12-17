"""SAKER_MODEL_PROVIDERS keeps Saker Code on the providers you pay for (a person's own key still works)."""
from __future__ import annotations

from app.ai import registry


def test_allow_list(monkeypatch):
    settings = registry.get_settings()
    for key in ("openai_api_key", "anthropic_api_key", "google_api_key", "xai_api_key"):
        monkeypatch.setattr(settings, key, "k", raising=False)
    monkeypatch.setenv("SAKER_MODEL_PROVIDERS", "openai")
    assert registry.provider_configured("openai")
    assert not registry.provider_configured("anthropic")
    assert not registry.provider_configured("google")
    token = registry._user_keys.set({"anthropic": "own-key"})
    try:
        assert registry.provider_configured("anthropic")
    finally:
        registry._user_keys.reset(token)
    monkeypatch.setenv("SAKER_MODEL_PROVIDERS", "openai,gemini")
    assert registry.provider_configured("google")
    monkeypatch.delenv("SAKER_MODEL_PROVIDERS")
    assert registry.provider_configured("anthropic")
