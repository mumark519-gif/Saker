from __future__ import annotations

from contextvars import ContextVar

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
    ModelSpec("openai:gpt-6.2-astra", "openai", "GPT-6.2 Astra", ("agent", "reasoning", "coding"), ("stream", "tools"), True, "frontier"),
    ModelSpec("openai:gpt-6.2-sol", "openai", "GPT-6.2 Sol", ("agent", "coding", "reasoning"), ("stream", "tools"), True, "frontier"),
    ModelSpec("anthropic:claude-opus-5-5", "anthropic", "Claude Opus 5.5", ("agent", "reasoning", "coding"), ("stream", "tools"), True, "frontier"),
    ModelSpec("anthropic:claude-fable-5-2", "anthropic", "Claude Fable 5.2", ("agent", "reasoning", "coding"), ("stream", "tools"), False, "frontier"),
    ModelSpec("anthropic:claude-sonnet-5-5", "anthropic", "Claude Sonnet 5.5", ("coding", "reasoning", "agent"), ("stream", "tools"), True, "standard"),
    ModelSpec("google:gemini-4-carbon", "google", "Gemini 4 Carbon", ("agent", "reasoning", "coding"), ("stream", "tools"), True, "frontier"),
    ModelSpec("google:gemini-4-neon", "google", "Gemini 4 Neon", ("agent", "coding", "reasoning"), ("stream", "tools"), True, "frontier"),
    ModelSpec("google:gemini-4-hydrogen", "google", "Gemini 4 Hydrogen", ("agent", "coding"), ("stream", "tools"), False, "standard"),
    ModelSpec("google:gemini-4-argon", "google", "Gemini 4 Argon", ("agent", "coding", "reasoning"), ("stream", "tools"), False, "standard"),
    ModelSpec("anthropic:claude-sonnet-4-5-20250929", "anthropic", "Claude Sonnet 4.5 (legacy snapshot)", ("coding", "reasoning"), ("stream", "tools"), False, "legacy"),
    ModelSpec("openai:gpt-4o", "openai", "GPT-4o", ("coding", "reasoning"), ("stream", "tools"), False, "standard"),
    ModelSpec("google:gemini-2.5-pro", "google", "Gemini 2.5 Pro (legacy)", ("reasoning", "coding"), ("stream", "tools"), False, "legacy"),
)


# Keys a user brought themselves, bound for the current request or agent run.
# A user's own key is preferred over Saker's key for that provider.
_user_keys: ContextVar[dict[str, str]] = ContextVar("saker_user_provider_keys", default={})


def bind_user_keys(keys: dict[str, str]) -> None:
    _user_keys.set({k: v for k, v in keys.items() if v})


def using_user_key(provider: str) -> bool:
    return bool(_user_keys.get().get(provider))


def provider_key(provider: str) -> str:
    own = _user_keys.get().get(provider)
    if own:
        return own
    s = get_settings()
    mapping = {
        "openai": s.openai_api_key,
        "anthropic": s.anthropic_api_key,
        "google": s.google_api_key,
        "xai": s.xai_api_key,
    }
    return (mapping.get(provider) or "").strip()


def provider_configured(provider: str) -> bool:
    return bool(provider_key(provider))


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
    settings = get_settings()
    for mid in [x.strip() for x in settings.model_fallback_ids.split(",") if x.strip()]:
        if mid != preferred and mid not in ordered and get_model(mid):
            spec = get_model(mid)
            if spec and provider_configured(spec.provider):
                ordered.append(mid)
    if not ordered and preferred_spec and preferred_spec.provider:
        return []
    return ordered


AUTO = "auto"


def resolve_model_id(model_id: str | None, task: str = "agent") -> str:
    """'Auto' (or nothing) becomes the best model that's set up right now; any other id is kept as chosen."""
    if not model_id or model_id.strip().lower() == AUTO:
        return route_model_id(task)
    return model_id


def route_model_id(task: str = "routine", preferred: str | None = None) -> str:
    """Route without silently charging a more expensive model than the caller selected."""
    if preferred:
        if get_model(preferred):
            spec = get_model(preferred)
            if spec and provider_configured(spec.provider):
                return preferred
    difficulty = (task or "routine").lower()
    if difficulty in {"difficult", "frontier", "complex", "agent"}:
        candidates = (
            "openai:gpt-6.2-astra",
            "anthropic:claude-opus-5-5",
            "google:gemini-4-carbon",
            "xai:grok-4.7",
        )
    else:
        candidates = (
            "openai:gpt-6.2-sol",
            "anthropic:claude-sonnet-5-5",
            "google:gemini-4-neon",
            "xai:grok-4.7",
        )
    for mid in candidates:
        spec = get_model(mid)
        if spec and provider_configured(spec.provider):
            return mid
    return default_model_id()


async def provider_health() -> dict[str, dict[str, object]]:
    """Live lightweight provider availability probe; credentials never leave server."""
    import httpx

    settings = get_settings()
    checks: dict[str, dict[str, object]] = {}
    async with httpx.AsyncClient(timeout=20) as client:
        if settings.openai_api_key:
            try:
                r = await client.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {settings.openai_api_key}"})
                checks["openai"] = {"ok": r.status_code == 200, "status": r.status_code}
            except Exception as exc:
                checks["openai"] = {"ok": False, "error": str(exc)}
        else:
            checks["openai"] = {"ok": False, "status": "not_configured"}
        if settings.anthropic_api_key:
            try:
                r = await client.get("https://api.anthropic.com/v1/models", headers={"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01"})
                checks["anthropic"] = {"ok": r.status_code == 200, "status": r.status_code}
            except Exception as exc:
                checks["anthropic"] = {"ok": False, "error": str(exc)}
        else:
            checks["anthropic"] = {"ok": False, "status": "not_configured"}
        if settings.google_api_key:
            try:
                r = await client.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": settings.google_api_key, "pageSize": 1})
                checks["google"] = {"ok": r.status_code == 200, "status": r.status_code}
            except Exception as exc:
                checks["google"] = {"ok": False, "error": str(exc)}
        else:
            checks["google"] = {"ok": False, "status": "not_configured"}
        if settings.xai_api_key:
            try:
                r = await client.get("https://api.x.ai/v1/models", headers={"Authorization": f"Bearer {settings.xai_api_key}"})
                checks["xai"] = {"ok": r.status_code == 200, "status": r.status_code}
            except Exception as exc:
                checks["xai"] = {"ok": False, "error": str(exc)}
        else:
            checks["xai"] = {"ok": False, "status": "not_configured"}
    return checks
