"""A provider timing out or dropping the connection is handled like a 5xx: retry, then the next model."""
from __future__ import annotations

import asyncio
import time

import httpx
import pytest
from app.ai import adapters, registry

MSG = [{"role": "user", "content": "hi"}]


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    registry._down.clear()
    monkeypatch.setattr(registry, "provider_configured", lambda provider: True)
    monkeypatch.setattr(adapters, "provider_configured", lambda provider: True)

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr(adapters.asyncio, "sleep", no_wait)
    yield
    registry._down.clear()


def _ok(mid: str, text: str = "ok") -> adapters.CompletionResult:
    return adapters.CompletionResult(text=text, model_id=mid, tokens_in=1, tokens_out=1, provider=mid.split(":")[0])


def test_network_errors_become_provider_errors(monkeypatch):
    async def dropped(*_a, **_k):
        raise httpx.ReadError("connection dropped")

    async def timing_out(*_a, **_k):
        raise httpx.ReadTimeout("read timed out")

    monkeypatch.setattr(adapters, "_anthropic_chat", dropped)
    with pytest.raises(adapters.ProviderError) as info:
        asyncio.run(adapters.complete("anthropic:claude-sonnet-5-5", MSG))
    assert info.value.retryable  # a dropped connection is worth a quick retry
    monkeypatch.setattr(adapters, "_anthropic_chat", timing_out)
    with pytest.raises(adapters.ProviderError) as info:
        asyncio.run(adapters.complete("anthropic:claude-sonnet-5-5", MSG))
    assert not info.value.retryable  # a timeout already waited the full time: no second wait
    assert "network error" in str(info.value)


def test_timeout_moves_to_the_next_model_without_waiting_again(monkeypatch):
    calls: list[str] = []

    async def timing_out(model_id, *_a, **_k):
        calls.append(model_id)
        raise httpx.ReadTimeout("read timed out")

    async def answers(model_id, *_a, **_k):
        calls.append(model_id)
        return _ok(model_id)

    monkeypatch.setattr(adapters, "_anthropic_chat", timing_out)
    monkeypatch.setattr(adapters, "_openai_chat", answers)
    result = asyncio.run(adapters.complete_with_fallback("anthropic:claude-sonnet-5-5", MSG))
    assert result.model_id == "openai:gpt-6.2-sol"
    assert calls == ["anthropic:claude-sonnet-5-5", "openai:gpt-6.2-sol"]
    assert registry.is_down("anthropic")


def test_dropped_connection_falls_over_and_cools_the_provider(monkeypatch):
    calls: list[str] = []

    async def dropping(model_id, *_a, **_k):
        calls.append(model_id)
        raise httpx.ConnectError("connection reset")

    async def answers(model_id, *_a, **_k):
        calls.append(model_id)
        return _ok(model_id)

    monkeypatch.setattr(adapters, "_anthropic_chat", dropping)
    monkeypatch.setattr(adapters, "_openai_chat", answers)
    result = asyncio.run(adapters.complete_with_fallback("anthropic:claude-sonnet-5-5", MSG))
    assert result.model_id == "openai:gpt-6.2-sol"
    assert calls.count("anthropic:claude-sonnet-5-5") == 3  # three tries, then the next model
    assert registry.is_down("anthropic")
    # The next request goes to the healthy provider first instead of waiting on the failing one again.
    calls.clear()
    asyncio.run(adapters.complete_with_fallback("anthropic:claude-sonnet-5-5", MSG))
    assert calls[0] == "openai:gpt-6.2-sol"


def test_a_short_cooldown_never_shortens_a_longer_one():
    registry.mark_down("anthropic", 15 * 60)
    long_until = registry._down["anthropic"]
    registry.mark_down("anthropic", 60)
    assert registry._down["anthropic"] == long_until
    assert registry._down["anthropic"] > time.monotonic() + 14 * 60


def test_stream_falls_over_when_the_first_provider_fails_before_any_text(monkeypatch):
    async def dead(*_a, **_k):
        raise httpx.ConnectTimeout("connect timed out")
        yield ""  # pragma: no cover - makes this an async generator

    async def live(*_a, **_k):
        for part in ("Hel", "lo"):
            yield part

    monkeypatch.setattr(adapters, "_anthropic_stream", dead)
    monkeypatch.setattr(adapters, "_openai_compatible_stream", live)

    async def collect():
        return [c async for c in adapters.stream_complete("anthropic:claude-sonnet-5-5", MSG)]

    assert asyncio.run(collect()) == ["Hel", "lo"]
    assert registry.is_down("anthropic")


def test_stream_that_breaks_partway_does_not_glue_on_a_second_answer(monkeypatch):
    second = {"called": False}

    async def breaks(*_a, **_k):
        yield "The first half"
        raise httpx.ReadError("connection dropped")

    async def other(*_a, **_k):
        second["called"] = True
        yield "A different answer"

    monkeypatch.setattr(adapters, "_anthropic_stream", breaks)
    monkeypatch.setattr(adapters, "_openai_compatible_stream", other)
    got: list[str] = []

    async def collect():
        async for c in adapters.stream_complete("anthropic:claude-sonnet-5-5", MSG):
            got.append(c)

    with pytest.raises(adapters.ProviderError) as info:
        asyncio.run(collect())
    assert got == ["The first half"]
    assert second["called"] is False
    assert "stopped partway" in str(info.value)
