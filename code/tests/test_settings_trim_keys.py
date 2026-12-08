from app.config import Settings


def test_pasted_keys_lose_stray_whitespace(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test\n\n\n")
    monkeypatch.setenv("PADDLE_API_KEY", " pdl \n")
    monkeypatch.setenv("SAKER_INTERNAL_TOKEN", "token\n")
    s = Settings()
    assert s.openai_api_key == "sk-test"
    assert s.paddle_api_key == "pdl"
    assert s.saker_internal_token == "token"
