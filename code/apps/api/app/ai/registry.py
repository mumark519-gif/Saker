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
    # Same lineup, names and order as Saker Work (work/app/services/work_models.py); tests/test_model_parity.py checks it.
    ModelSpec("anthropic:claude-fable-5-2", "anthropic", "Claude Fable 5.2", ("agent", "reasoning", "coding"), ("stream", "tools"), False, "frontier"),
    ModelSpec("anthropic:claude-opus-5-6", "anthropic", "Claude Opus 5.6", ("agent", "reasoning", "coding"), ("stream", "tools"), True, "frontier"),
    ModelSpec("anthropic:claude-sonnet-5-6", "anthropic", "Claude Sonnet 5.6", ("coding", "reasoning", "agent"), ("stream", "tools"), True, "standard"),
    ModelSpec("anthropic:claude-haiku-5-5", "anthropic", "Claude Haiku 5.5", ("coding", "agent"), ("stream", "tools"), False, "fast"),
    ModelSpec("openai:gpt-6.3-astra", "openai", "GPT-6.3 Astra", ("agent", "reasoning", "coding"), ("stream", "tools"), True, "frontier"),
    ModelSpec("openai:gpt-6.2-sol", "openai", "GPT-6.2 Sol", ("agent", "coding", "reasoning"), ("stream", "tools"), True, "standard"),
    ModelSpec("openai:gpt-6-luna", "openai", "GPT-6 Luna", ("coding", "agent"), ("stream", "tools"), False, "fast"),
    ModelSpec("google:gemini-4-carbon", "google", "Gemini 4 Carbon", ("agent", "reasoning", "coding"), ("stream", "tools"), False, "frontier"),
    ModelSpec("google:gemini-4-neon", "google", "Gemini 4 Neon", ("agent", "coding", "reasoning"), ("stream", "tools"), False, "standard"),
    ModelSpec("google:gemini-4-hydrogen", "google", "Gemini 4 Hydrogen", ("agent", "coding"), ("stream", "tools"), False, "fast"),
    ModelSpec("xai:grok-4.7", "xai", "Grok 4.7", ("agent", "coding", "reasoning"), ("stream", "tools"), False, "standard"),
)
# One line on what each model is for, shown in the picker (the same words as Saker Work).
DESCRIPTIONS = {
    "anthropic:claude-fable-5-2": "Most capable, for the hardest work",
    "anthropic:claude-opus-5-6": "For complex work",
    "anthropic:claude-sonnet-5-6": "Most efficient for everyday tasks",
    "anthropic:claude-haiku-5-5": "Fastest, for quick tasks",
    "openai:gpt-6.3-astra": "OpenAI's most capable, for complex work",
    "openai:gpt-6.2-sol": "Most efficient for everyday tasks",
    "openai:gpt-6-luna": "OpenAI's fastest and lightest, for quick tasks",
    "google:gemini-4-carbon": "Google's model for complex work",
    "google:gemini-4-neon": "Google's model for deeper analysis",
    "google:gemini-4-hydrogen": "Google's fastest, for quick tasks",
    "xai:grok-4.7": "xAI's model for code and agents",
}
# Earlier ids, so saved choices and old automations keep working.
RENAMED = {"openai:gpt-6.2-astra": "openai:gpt-6.3-astra", "google:gemini-4-argon": "google:gemini-4-carbon",
           "anthropic:claude-opus-5-5": "anthropic:claude-opus-5-6",
           "anthropic:claude-sonnet-5-5": "anthropic:claude-sonnet-5-6"}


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
    """A provider can run requests: there's a key, and (for Saker's own keys) SAKER_MODEL_PROVIDERS, when set,
    includes it. That list is the providers you pay for; a person's own key always counts."""
    if _user_keys.get().get(provider):
        return True
    import os

    allowed = {p.strip().lower() for p in (os.getenv("SAKER_MODEL_PROVIDERS") or "").split(",") if p.strip()}
    if allowed and provider not in allowed and not (provider == "google" and "gemini" in allowed):
        return False
    return bool(provider_key(provider))


def list_models(plan: str | None = None) -> list[dict]:
    from app.services.plans import MAX_ONLY_MODELS, plan_allows, usage_weight

    out = []
    for m in MODELS:
        out.append(
            {
                "id": m.id,
                "provider": m.provider,
                "name": m.name,
                "description": DESCRIPTIONS.get(m.id, ""),
                "roles": list(m.roles),
                "capabilities": list(m.capabilities),
                "configured": provider_configured(m.provider),
                "popular": m.popular,
                "tier": m.tier,
                "usage": usage_weight(m.id),
                # Claude Fable and GPT Astra are on Max and above, and Free has only the low-cost models; the picker
                # shows the rest locked, with the plan that unlocks them.
                "plan_locked": not plan_allows(m.id, plan),
                "plan_needed": "max" if m.id in MAX_ONLY_MODELS else "pro",
            }
        )
    # The lineup's own order (Claude, GPT, Gemini), the ones that are set up first.
    out.sort(key=lambda row: 0 if row["configured"] else 1)
    return out


def get_model(model_id: str) -> ModelSpec | None:
    model_id = RENAMED.get(model_id, model_id)
    for m in MODELS:
        if m.id == model_id:
            return m
    return None


def default_model_id() -> str:
    from app.services.plans import FREE_MODELS, MAX_ONLY_MODELS

    # A low-cost model every plan includes (Free too) comes first, so the default works for everyone.
    for m in MODELS:
        if m.id in FREE_MODELS and provider_configured(m.provider):
            return m.id
    for m in MODELS:
        if m.popular and m.id not in MAX_ONLY_MODELS and provider_configured(m.provider):
            return m.id
    # Nothing popular is set up: still never default to a Max-only model, so every plan can use the default.
    for m in MODELS:
        if m.id not in MAX_ONLY_MODELS and provider_configured(m.provider):
            return m.id
    return next((m.id for m in MODELS if m.id in FREE_MODELS), next(m.id for m in MODELS if m.id not in MAX_ONLY_MODELS))


# The same tier on the other provider, so a provider that's out of credit or failing never stops the work.
# A Max-only model (Fable, Astra) is never a stand-in for another model, so no plan gets it by accident.
COUNTERPART = {
    "anthropic:claude-fable-5-2": "openai:gpt-6.3-astra", "openai:gpt-6.3-astra": "anthropic:claude-opus-5-6",
    "anthropic:claude-opus-5-6": "openai:gpt-6.2-sol",
    "anthropic:claude-sonnet-5-6": "openai:gpt-6.2-sol", "anthropic:claude-haiku-5-5": "openai:gpt-6.2-sol",
    "openai:gpt-6.2-sol": "anthropic:claude-sonnet-5-6",
    "openai:gpt-6-luna": "anthropic:claude-haiku-5-5",
    "xai:grok-4.7": "openai:gpt-6.2-sol",
}
# When Claude and GPT both can't answer, Gemini of the same tier takes the turn.
GEMINI_FOR_TIER = {"frontier": "google:gemini-4-carbon", "standard": "google:gemini-4-neon", "fast": "google:gemini-4-hydrogen"}
_down: dict[str, float] = {}


def mark_down(provider: str, seconds: float) -> None:
    import time

    # Never shorten a longer mark (15 minutes for an empty credit balance) with a short one.
    _down[provider] = max(_down.get(provider, 0), time.monotonic() + seconds)


def is_down(provider: str) -> bool:
    import time

    return _down.get(provider, 0) > time.monotonic()


def fallback_model_ids(preferred: str) -> list[str]:
    from app.services.plans import MAX_ONLY_MODELS

    preferred = RENAMED.get(preferred, preferred)
    preferred_spec = get_model(preferred)
    ordered: list[str] = []
    if preferred_spec and provider_configured(preferred_spec.provider):
        ordered.append(preferred)
    twin = COUNTERPART.get(preferred)
    if twin and get_model(twin) and provider_configured(get_model(twin).provider):
        ordered.append(twin)
    third = GEMINI_FOR_TIER.get(preferred_spec.tier if preferred_spec else "standard")
    if third and third not in ordered and get_model(third) and provider_configured("google"):
        ordered.append(third)
    settings = get_settings()
    for mid in [x.strip() for x in settings.model_fallback_ids.split(",") if x.strip()]:
        if mid in MAX_ONLY_MODELS and preferred not in MAX_ONLY_MODELS:
            continue
        if mid != preferred and mid not in ordered and get_model(mid):
            spec = get_model(mid)
            if spec and provider_configured(spec.provider):
                ordered.append(mid)
    if not ordered and preferred_spec and preferred_spec.provider:
        return []
    # Providers that just ran out of credit or failed go last.
    return [m for m in ordered if not is_down(m.split(":", 1)[0])] + [m for m in ordered if is_down(m.split(":", 1)[0])]


AUTO = "auto"


def resolve_model_id(model_id: str | None, task: str = "agent") -> str:
    """'Auto' (or nothing) becomes the best model that's set up right now; any other id is kept as chosen."""
    if not model_id or model_id.strip().lower() == AUTO:
        return route_model_id(task)
    return RENAMED.get(model_id, model_id)


def route_model_id(task: str = "routine", preferred: str | None = None) -> str:
    """Route without silently charging a more expensive model than the caller selected."""
    if preferred:
        if get_model(preferred):
            spec = get_model(preferred)
            if spec and provider_configured(spec.provider):
                return preferred
    difficulty = (task or "routine").lower()
    # Everyday agent work goes to the efficient tier; frontier models (which use limits faster) when asked for.
    # Auto never picks a Max-only model (Fable, Astra), so it works the same on every plan.
    if difficulty == "completion":  # suggestions as you type, commit messages: fast and light
        candidates = (
            "openai:gpt-6-luna",
            "anthropic:claude-haiku-5-5",
            "google:gemini-4-hydrogen",
            "openai:gpt-6.2-sol",
        )
    elif difficulty in {"difficult", "frontier", "complex"}:
        candidates = (
            "anthropic:claude-opus-5-6",
            "google:gemini-4-carbon",
            "openai:gpt-6.2-sol",
        )
    else:
        candidates = (
            "openai:gpt-6.2-sol",
            "anthropic:claude-sonnet-5-6",
            "google:gemini-4-neon",
        )
    ready = [mid for mid in candidates if get_model(mid) and provider_configured(get_model(mid).provider)]
    for mid in ready:
        if not is_down(mid.split(":", 1)[0]):
            return mid
    if ready:
        return ready[0]
    return candidates[0] if difficulty == "completion" else default_model_id()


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
                r = await client.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1}, headers={"x-goog-api-key": settings.google_api_key})
                checks["google"] = {"ok": r.status_code == 200, "status": r.status_code}
            except Exception as exc:
                checks["google"] = {"ok": False, "error": str(exc)}
        else:
            checks["google"] = {"ok": False, "status": "not_configured"}
    return checks
