from app.core.settings import env_secret


def test_pasted_keys_lose_stray_whitespace(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test\n\n\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  sk-ant ")
    assert env_secret("OPENAI_API_KEY") == "sk-test"
    assert env_secret("ANTHROPIC_API_KEY") == "sk-ant"


def test_blank_or_missing_key_uses_default(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", " \n")
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    assert env_secret("OPENAI_API_KEY") is None
    assert env_secret("XAI_API_KEY", "fallback") == "fallback"
