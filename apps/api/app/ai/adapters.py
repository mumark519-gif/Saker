from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.ai.registry import get_model, provider_configured
from app.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class CompletionResult:
    text: str
    model_id: str
    tokens_in: int
    tokens_out: int
    provider: str
    raw: dict[str, Any] | None = None


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def _split_model(model_id: str) -> tuple[str, str]:
    if ":" not in model_id:
        raise ProviderError(f"Invalid model id: {model_id}")
    provider, name = model_id.split(":", 1)
    return provider, name


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=0.5, min=0.5, max=4), reraise=True)
async def complete(model_id: str, messages: list[dict[str, str]], *, temperature: float = 0.2) -> CompletionResult:
    spec = get_model(model_id)
    if not spec:
        raise ProviderError(f"Unknown model: {model_id}")
    if not provider_configured(spec.provider):
        raise ProviderError(f"Provider {spec.provider} is not configured (missing API key)")

    provider, name = _split_model(model_id)
    if provider == "openai":
        return await _openai_chat(model_id, name, messages, temperature)
    if provider == "anthropic":
        return await _anthropic_chat(model_id, name, messages, temperature)
    if provider == "google":
        return await _google_chat(model_id, name, messages, temperature)
    if provider == "xai":
        return await _xai_chat(model_id, name, messages, temperature)
    raise ProviderError(f"No adapter for provider {provider}")


async def complete_with_fallback(model_id: str, messages: list[dict[str, str]]) -> CompletionResult:
    from app.ai.registry import fallback_model_ids

    errors: list[str] = []
    for mid in fallback_model_ids(model_id):
        try:
            return await complete(mid, messages)
        except ProviderError as exc:
            errors.append(f"{mid}: {exc}")
            continue
    raise ProviderError("All configured providers failed: " + "; ".join(errors or ["none configured"]))


async def stream_complete(model_id: str, messages: list[dict[str, str]]) -> AsyncIterator[str]:
    """Yield text chunks. Providers without streaming fall back to one-shot chunking."""
    result = await complete_with_fallback(model_id, messages)
    text = result.text
    step = max(24, len(text) // 40 or 1)
    for i in range(0, len(text), step):
        yield text[i : i + step]


async def _openai_chat(model_id: str, name: str, messages: list[dict[str, str]], temperature: float) -> CompletionResult:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}"},
            json={"model": name, "messages": messages, "temperature": temperature},
        )
    if resp.status_code >= 400:
        raise ProviderError(f"OpenAI error {resp.status_code}: {resp.text[:300]}", retryable=resp.status_code >= 500)
    data = resp.json()
    text = data["choices"][0]["message"]["content"] or ""
    usage = data.get("usage") or {}
    return CompletionResult(
        text=text,
        model_id=model_id,
        tokens_in=int(usage.get("prompt_tokens") or 0),
        tokens_out=int(usage.get("completion_tokens") or 0),
        provider="openai",
        raw=data,
    )


async def _anthropic_chat(model_id: str, name: str, messages: list[dict[str, str]], temperature: float) -> CompletionResult:
    settings = get_settings()
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    converted = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": settings.anthropic_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": name,
                "max_tokens": 4096,
                "temperature": temperature,
                "system": system or "You are Kernel AI, a coding assistant.",
                "messages": converted or [{"role": "user", "content": "Hello"}],
            },
        )
    if resp.status_code >= 400:
        raise ProviderError(f"Anthropic error {resp.status_code}: {resp.text[:300]}", retryable=resp.status_code >= 500)
    data = resp.json()
    parts = data.get("content") or []
    text = "".join(p.get("text", "") for p in parts if p.get("type") == "text")
    usage = data.get("usage") or {}
    return CompletionResult(
        text=text,
        model_id=model_id,
        tokens_in=int(usage.get("input_tokens") or 0),
        tokens_out=int(usage.get("output_tokens") or 0),
        provider="anthropic",
        raw=data,
    )


async def _google_chat(model_id: str, name: str, messages: list[dict[str, str]], temperature: float) -> CompletionResult:
    settings = get_settings()
    contents = []
    for m in messages:
        role = "user" if m["role"] != "assistant" else "model"
        contents.append({"role": role, "parts": [{"text": m["content"]}]})
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent"
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            url,
            params={"key": settings.google_api_key},
            json={"contents": contents, "generationConfig": {"temperature": temperature}},
        )
    if resp.status_code >= 400:
        raise ProviderError(f"Gemini error {resp.status_code}: {resp.text[:300]}", retryable=resp.status_code >= 500)
    data = resp.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError(f"Gemini empty response: {json.dumps(data)[:300]}") from exc
    usage = data.get("usageMetadata") or {}
    return CompletionResult(
        text=text,
        model_id=model_id,
        tokens_in=int(usage.get("promptTokenCount") or 0),
        tokens_out=int(usage.get("candidatesTokenCount") or 0),
        provider="google",
        raw=data,
    )


async def _xai_chat(model_id: str, name: str, messages: list[dict[str, str]], temperature: float) -> CompletionResult:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            "https://api.x.ai/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.xai_api_key}"},
            json={"model": name, "messages": messages, "temperature": temperature},
        )
    if resp.status_code >= 400:
        raise ProviderError(f"xAI error {resp.status_code}: {resp.text[:300]}", retryable=resp.status_code >= 500)
    data = resp.json()
    text = data["choices"][0]["message"]["content"] or ""
    usage = data.get("usage") or {}
    return CompletionResult(
        text=text,
        model_id=model_id,
        tokens_in=int(usage.get("prompt_tokens") or 0),
        tokens_out=int(usage.get("completion_tokens") or 0),
        provider="xai",
        raw=data,
    )
