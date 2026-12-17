"""Model calls reuse the provider's prompt cache, and cached input counts toward plans at its real (lower) price."""
from __future__ import annotations

import asyncio

from app.ai import adapters


def test_cached_input_is_counted_at_its_real_price():
    assert adapters.anthropic_billed_input({"input_tokens": 1000, "cache_read_input_tokens": 50_000,
                                            "cache_creation_input_tokens": 2000}) == 1000 + 5000 + 2500
    assert adapters.cached_billed_input(60_000, 50_000, 0.1) == 15_000
    assert adapters.cached_billed_input(1000, 5000, 0.1) == 100  # never more cached than sent
    assert adapters.cached_billed_input(1000, 0, 0.1) == 1000


def test_anthropic_calls_mark_cache_points(monkeypatch):
    sent = {}

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"content": [{"type": "text", "text": "ok"}],
                    "usage": {"input_tokens": 10, "cache_read_input_tokens": 1000, "output_tokens": 5}}

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            sent.update(json)
            return Response()

    monkeypatch.setattr(adapters.httpx, "AsyncClient", Client)
    monkeypatch.setattr(adapters, "provider_key", lambda provider: "k")
    tools = [{"type": "function", "function": {"name": n, "description": "d", "parameters": {"type": "object"}}}
             for n in ("read_file", "run_terminal")]
    result = asyncio.run(adapters._anthropic_chat("anthropic:x", "claude-x", [
        {"role": "system", "content": "rules"}, {"role": "user", "content": "build it"},
        {"role": "assistant", "content": "ok"}, {"role": "user", "content": "results"}], 0.2, tools=tools))
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert sent["tools"][-1]["cache_control"] == {"type": "ephemeral"} and "cache_control" not in sent["tools"][0]
    assert sent["messages"][-1]["content"][-1] == {"type": "text", "text": "results", "cache_control": {"type": "ephemeral"}}
    assert sent["messages"][0]["content"] == "build it"
    assert result.tokens_in == 10 + 100
