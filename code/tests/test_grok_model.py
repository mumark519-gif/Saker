"""Grok 4.7 in Saker Code: xAI speaks OpenAI's Responses API at api.x.ai, with its own key and its own price."""
import asyncio

import httpx

from app.ai import adapters, registry
from app.services import plans, provider_keys


def test_grok_is_offered_priced_and_keyed(monkeypatch):
    spec = registry.get_model("xai:grok-4.7")
    assert spec and spec.provider == "xai" and spec.name == "Grok 4.7"
    assert plans.MODEL_CREDIT_RATES["xai:grok-4.7"]["out_per_1k"] >= 66  # never below xAI's own price
    assert "xai" in provider_keys.PROVIDERS
    registry.bind_user_keys({"xai": "xai-own-key"})
    try:
        assert registry.provider_key("xai") == "xai-own-key" and registry.provider_configured("xai")
    finally:
        registry.bind_user_keys({})


def test_grok_calls_go_to_xai(monkeypatch):
    seen = {}

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            seen.update(url=url, auth=headers["Authorization"], model=json["model"])
            return httpx.Response(200, json={"output": [{"type": "message", "content": [{"type": "output_text", "text": "hi"}]}],
                                             "usage": {"input_tokens": 3, "output_tokens": 1}})

    monkeypatch.setattr(adapters.httpx, "AsyncClient", Client)
    registry.bind_user_keys({"xai": "xai-test-key"})
    try:
        result = asyncio.run(adapters.complete("xai:grok-4.7", [{"role": "user", "content": "hello"}]))
    finally:
        registry.bind_user_keys({})
    assert seen == {"url": "https://api.x.ai/v1/responses", "auth": "Bearer xai-test-key", "model": "grok-4.7"}
    assert result.text == "hi" and result.provider == "xai"
