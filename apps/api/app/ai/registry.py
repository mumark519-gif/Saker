from __future__ import annotations

from dataclasses import dataclass

from app.config import get_settings


@dataclass(frozen=True)
class ModelSpec:
    id: str
    provider: str
    name: str
    roles: tuple[str, ...]
    capabilities: tuple[str, ...]


MODELS: tuple[ModelSpec, ...] = (
    ModelSpec("openai:gpt-4o", "openai", "GPT-4o", ("coding", "reasoning"), ("stream", "tools")),
    ModelSpec("openai:gpt-4o-mini", "openai", "GPT-4o mini", ("fast", "coding"), ("stream", "tools")),
    ModelSpec("anthropic:claude-sonnet-4-5", "anthropic", "Claude Sonnet 4.5", ("coding", "reasoning"), ("stream", "tools")),
    ModelSpec("anthropic:claude-haiku-4-5", "anthropic", "Claude Haiku 4.5", ("fast",), ("stream", "tools")),
    ModelSpec("google:gemini-2.0-flash", "google", "Gemini 2.0 Flash", ("fast", "coding"), ("stream", "tools")),
    ModelSpec("google:gemini-2.5-pro", "google", "Gemini 2.5 Pro", ("reasoning", "coding"), ("stream", "tools")),
    ModelSpec("xai:grok-2", "xai", "Grok 2", ("coding", "reasoning"), ("stream", "tools")),
    ModelSpec("xai:grok-2-mini", "xai", "Grok 2 mini", ("fast",), ("stream", "tools")),
)


def provider_configured(provider: str) -> bool:
    s = get_settings()
    mapping = {
        "openai": s.openai_api_key,
        "anthropic": s.anthropic_api_key,
        "google": s.google_api_key,
        "xai": s.xai_api_key,
    }
    return bool(mapping.get(provider, "").strip())


def list_models() -> list[dict]:
    out = []
    for m in MODELS:
        out.append(
            {
                "id": m.id,
                "provider": m.provider,
                "name": m.name,
                "roles": list(m.roles),
                "capabilities": list(m.capabilities),
                "configured": provider_configured(m.provider),
            }
        )
    return out


def get_model(model_id: str) -> ModelSpec | None:
    for m in MODELS:
        if m.id == model_id:
            return m
    return None


def fallback_model_ids(preferred: str) -> list[str]:
    preferred_spec = get_model(preferred)
    ordered = []
    if preferred_spec and provider_configured(preferred_spec.provider):
        ordered.append(preferred)
    for m in MODELS:
        if m.id == preferred:
            continue
        if provider_configured(m.provider):
            ordered.append(m.id)
    return ordered
