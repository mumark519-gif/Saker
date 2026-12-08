from app.ai.registry import list_models, provider_configured


def test_model_registry_lists_priority_providers():
    models = list_models()
    providers = {m["provider"] for m in models}
    assert {"openai", "anthropic", "google"} <= providers and "xai" not in providers  # Grok was removed
    for m in models:
        assert "configured" in m
        assert isinstance(m["configured"], bool)


def test_unconfigured_provider_is_false_without_keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    monkeypatch.setenv("XAI_API_KEY", "")
    from app.config import get_settings

    get_settings.cache_clear()
    assert provider_configured("openai") is False
