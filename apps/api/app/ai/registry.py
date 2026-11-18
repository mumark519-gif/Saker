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
    popular: bool = False
    tier: str = "frontier"  # frontier | standard | fast


# Frontier / popular models first — API name is the segment after ":".
# Unconfigured providers stay unavailable; never fake completions.
MODELS: tuple[ModelSpec, ...] = (
    ModelSpec("xai:grok-4.7", "xai", "Grok 4.7", ("agent", "coding", "reasoning"), ("stream", "tools"), True, "frontier"),
    ModelSpec("openai:gpt-6-astra", "openai", "GPT-6 Astra", ("agent", "reasoning", "coding"), ("stream", "tools"), True, "frontier"),
    ModelSpec("openai:gpt-6-sol", "openai", "GPT-6 Sol", ("agent", "coding", "reasoning"), ("stream", "tools"), True, "frontier"),
    ModelSpec("anthropic:claude-opus-5.5", "anthropic", "Claude Opus 5.5", ("agent", "reasoning", "coding"), ("stream", "tools"), True, "frontier"),
    ModelSpec("anthropic:claude-fable-5.2", "anthropic", "Claude Fable 5.2", ("agent", "reasoning"), ("stream", "tools"), True, "frontier"),
    ModelSpec("google:gemini-4-argon", "google", "Gemini 4 Argon", ("agent", "coding", "reasoning"), ("stream", "tools"), True, "frontier"),
    ModelSpec("anthropic:claude-sonnet-4-5", "anthropic", "Claude Sonnet 4.5", ("coding", "reasoning"), ("stream", "tools"), True, "standard"),
    ModelSpec("openai:gpt-4o", "openai", "GPT-4o", ("coding", "reasoning"), ("stream", "tools"), False, "standard"),
    ModelSpec("google:gemini-2.5-pro", "google", "Gemini 2.5 Pro", ("reasoning", "coding"), ("stream", "tools"), False, "standard"),
    ModelSpec("xai:grok-2", "xai", "Grok 2", ("coding", "reasoning"), ("stream", "tools"), False, "standard"),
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
                "popular": m.popular,
                "tier": m.tier,
            }
        )
    # Popular frontier first
    out.sort(key=lambda row: (0 if row["popular"] else 1, 0 if row["configured"] else 1, row["name"]))
    return out


def get_model(model_id: str) -> ModelSpec | None:
    for m in MODELS:
        if m.id == model_id:
            return m
    return None


def default_model_id() -> str:
    for m in MODELS:
        if m.popular and provider_configured(m.provider):
            return m.id
    for m in MODELS:
        if provider_configured(m.provider):
            return m.id
    return MODELS[0].id


def fallback_model_ids(preferred: str) -> list[str]:
    preferred_spec = get_model(preferred)
    ordered: list[str] = []
    if preferred_spec and provider_configured(preferred_spec.provider):
        ordered.append(preferred)
    for m in MODELS:
        if m.id == preferred:
            continue
        if provider_configured(m.provider):
            ordered.append(m.id)
    return ordered
