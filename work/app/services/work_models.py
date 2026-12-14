"""Models and effort levels offered in the Saker message bar.

The picker shows real model names with their provider. A model is usable only
when its provider is configured on this server and a cost ceiling exists for
it, so Saker never offers a model that would fail. A choice is sent as
``"<model id>:<effort>"`` (for example ``"claude-sonnet-5-5:high"``). Older
choices (``auto``, ``fast``, ``thorough``, ``provider:<name>``, ``saker*``) are
still accepted.
"""
from __future__ import annotations

import json
import os

MODELS = [
    {"id": "auto", "label": "Auto", "provider": "auto",
     "description": "Picks the most efficient model for each task"},
    {"id": "claude-opus-5-5", "label": "Claude Opus 5.5", "provider": "anthropic",
     "description": "For complex work"},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "provider": "anthropic",
     "description": "Most efficient for everyday tasks"},
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5", "provider": "anthropic",
     "description": "Fastest, for quick tasks"},
    {"id": "gpt-6.2-astra", "label": "GPT-6.2 Astra", "provider": "openai",
     "description": "For complex work"},
    {"id": "gpt-6.2-sol", "label": "GPT-6.2 Sol", "provider": "openai",
     "description": "Most efficient for everyday tasks"},
    {"id": "gemini-4-carbon", "label": "Gemini 4 Carbon", "provider": "gemini",
     "description": "Google's model for complex work"},
    {"id": "gemini-4-neon", "label": "Gemini 4 Neon", "provider": "gemini",
     "description": "Google's model for deeper analysis"},
    {"id": "gemini-4-hydrogen", "label": "Gemini 4 Hydrogen", "provider": "gemini",
     "description": "Google's fastest, for quick tasks"},
    {"id": "grok-4.7", "label": "Grok 4.7", "provider": "xai",
     "description": "xAI's model for code and agents"},
]
BY_ID = {m["id"]: m for m in MODELS}
DEFAULT_MODEL = "auto"
PROVIDER_NAMES = {"auto": "Saker", "anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Google", "xai": "xAI"}

# ---------------------------------------------------------------- Auto, and switching providers when one fails
# Auto uses the provider set in SAKER_AUTO_PROVIDER (OpenAI unless set otherwise) when it's connected and working:
# an efficient model for everyday messages, a frontier one for high effort and Research. A provider that runs out of
# credit or fails is avoided for a while, and the same task carries on with the other one.
# Grok 4.7 is xAI's only model here, so it serves both tiers. Set SAKER_AUTO_PROVIDER=xai to make it Auto's first pick.
EFFICIENT = {"openai": "gpt-6.2-sol", "anthropic": "claude-sonnet-5-5", "gemini": "gemini-4-neon", "xai": "grok-4.7"}
FRONTIER = {"openai": "gpt-6.2-astra", "anthropic": "claude-opus-5-5", "gemini": "gemini-4-carbon", "xai": "grok-4.7"}
# The order Auto tries providers in after the preferred one, and the order stand-ins come in.
PROVIDER_ORDER = ("openai", "anthropic", "gemini", "xai")
COUNTERPART = {"claude-opus-5-5": "gpt-6.2-astra", "claude-sonnet-5-5": "gpt-6.2-sol", "claude-haiku-5-5": "gpt-6.2-sol",
               "gpt-6.2-astra": "claude-opus-5-5", "gpt-6.2-sol": "claude-sonnet-5-5",
               "gemini-4-carbon": "gpt-6.2-astra", "gemini-4-neon": "gpt-6.2-sol", "gemini-4-hydrogen": "gpt-6.2-sol",
               "grok-4.7": "gpt-6.2-sol"}
# The same tier on each provider, so a turn can move to whichever provider is still answering.
TIER = {"claude-opus-5-5": "frontier", "gpt-6.2-astra": "frontier", "gemini-4-carbon": "frontier"}


def stand_ins(model: str) -> list[str]:
    """Models of the same tier on the other providers, in the order to try them."""
    table = FRONTIER if TIER.get(model) == "frontier" else EFFICIENT
    mine = BY_ID.get(model, {}).get("provider")
    first = COUNTERPART.get(model)
    rest = [table[p] for p in PROVIDER_ORDER if p != mine and table[p] != first]
    return [m for m in [first, *rest] if m]
_down: dict[str, float] = {}


def mark_down(provider: str, seconds: float) -> None:
    import time

    _down[provider] = time.monotonic() + seconds


def is_down(provider: str) -> bool:
    import time

    return _down.get(provider, 0) > time.monotonic()


def task_providers() -> list[str]:
    """Providers that can run tasks now, the preferred one first."""
    from app.core.settings import settings

    keys = {"openai": bool(settings.openai_api_key), "anthropic": bool(settings.anthropic_api_key),
            "gemini": bool(settings.google_api_key), "xai": bool(settings.xai_api_key)}
    first = (os.getenv("SAKER_AUTO_PROVIDER") or "openai").strip().lower()
    order = [first] + [p for p in PROVIDER_ORDER if p != first]
    ready = [p for p in order if keys.get(p)]
    return [p for p in ready if not is_down(p)] or ready


def auto_model(effort: str, *, heavy: bool = False) -> str:
    providers = task_providers()
    provider = providers[0] if providers else "anthropic"
    return (FRONTIER if heavy or effort in {"high", "max"} else EFFICIENT)[provider]

# Earlier names for the same choices.
ALIASES = {"saker-max": "claude-opus-5-5", "saker": "claude-sonnet-5-5", "saker-swift": "claude-haiku-5-5",
           "gpt-6.1-terra": "gpt-6.2-sol",
           # Older Gemini names, and Grok 4.6 (removed; only Grok 4.7 is offered): saved choices keep working.
           "gemini-4-argon": "gemini-4-carbon", "gemini-3.8-flash": "gemini-4-hydrogen", "grok-4.6": "gpt-6.2-sol"}
# Providers Work tasks can run on today. Others stay listed, locked, until they're connected.
TASK_PROVIDERS = {"anthropic", "openai", "gemini", "xai"}

EFFORTS = {
    "low": {"label": "Low", "description": "Quick replies · uses the least of your limits", "max_tokens": 2048, "complexity": "simple"},
    "medium": {"label": "Medium", "description": "Balanced depth and speed", "max_tokens": 4096, "complexity": None},
    "high": {"label": "High", "description": "Thinks harder and writes more · uses your limits faster", "max_tokens": 8192, "complexity": "complex"},
    "max": {"label": "Max", "description": "Deepest work · uses your limits fastest", "max_tokens": 16000, "complexity": "complex"},
}
DEFAULT_EFFORT = "medium"
LEGACY = {"auto", "fast", "thorough"}


def _available_providers() -> set[str]:
    from app.intelligence.model_router import model_router

    try:
        return set(model_router.available())
    except Exception:  # noqa: BLE001 - listing choices must never fail the page
        return set()


def _ceilings() -> set[str]:
    from app.services.work_v1_budget import DEFAULT_MODEL_COST_CEILINGS

    keys = set(DEFAULT_MODEL_COST_CEILINGS)
    try:
        extra = json.loads(os.getenv("FALCON_WORK_MODEL_COST_CEILINGS_JSON", "{}") or "{}")
        if isinstance(extra, dict):
            keys |= set(extra)
    except (TypeError, ValueError):
        pass
    return keys


def list_choices() -> dict:
    providers = _available_providers()
    ceilings = _ceilings()
    models = []
    for m in MODELS:
        if m["id"] == "auto":
            ok = bool(providers & TASK_PROVIDERS)
            models.append({"id": "auto", "label": m["label"], "description": m["description"], "provider": "auto",
                           "provider_name": "Saker", "available": ok, "reason": None if ok else "No model is connected yet"})
            continue
        configured = m["provider"] in providers
        priced = f"{m['provider']}:{m['id']}" in ceilings
        runs = m["provider"] in TASK_PROVIDERS
        models.append({
            "id": m["id"], "label": m["label"], "description": m["description"],
            "provider": m["provider"], "provider_name": PROVIDER_NAMES[m["provider"]],
            # Like Claude: heavier models use your 5-hour and weekly limits faster (usage follows real model cost).
            "usage": usage_weight(m["provider"], m["id"]),
            "available": configured and priced and runs,
            "reason": None if configured and priced and runs else (
                "Coming soon to Work tasks" if not runs else
                "Not connected on this server" if not configured else "Not set up for tasks yet"),
        })
    efforts = [{"id": key, "label": e["label"], "description": e["description"]} for key, e in EFFORTS.items()]
    return {"models": models, "efforts": efforts, "default_model": DEFAULT_MODEL, "default_effort": DEFAULT_EFFORT}


def usage_weight(provider: str, model_id: str) -> float | None:
    """How fast this model uses the limits, compared with the everyday models (GPT-6.2 Sol, Claude Sonnet = 1)."""
    from app.services.work_v1_budget import DEFAULT_MODEL_COST_CEILINGS

    rate = DEFAULT_MODEL_COST_CEILINGS.get(f"{provider}:{model_id}")
    base = DEFAULT_MODEL_COST_CEILINGS.get("openai:gpt-6.2-sol")
    if not rate or not base:
        return None
    return round((rate["input_usd_per_million"] + rate["output_usd_per_million"])
                 / (base["input_usd_per_million"] + base["output_usd_per_million"]), 2)


def validate_choice(choice: str) -> str:
    if choice in LEGACY:
        return choice
    if choice.startswith("provider:"):
        name, _, effort = choice[len("provider:"):].partition(":")
        if name not in PROVIDER_NAMES:
            raise ValueError("Unknown model choice.")
        model = f"provider:{name}"
    else:
        model, _, effort = choice.partition(":")
        model = ALIASES.get(model, model)
        if model not in BY_ID:
            raise ValueError("Unknown model choice.")
    if effort and effort not in EFFORTS:
        raise ValueError("Unknown effort level.")
    return f"{model}:{effort or DEFAULT_EFFORT}"


def routing_for(choice: str | None) -> dict:
    """How a stored choice steers one model call: provider, model, complexity and output size."""
    if not choice or choice == "auto":
        choice = f"auto:{DEFAULT_EFFORT}"
    if choice == "fast":
        return {"complexity": "simple"}
    if choice == "thorough":
        return {"complexity": "complex"}
    if choice.startswith("provider:"):
        name, _, effort = choice[len("provider:"):].partition(":")
        model = None
    else:
        name, _, effort = choice.partition(":")
        if name == "auto":
            name = auto_model(effort or DEFAULT_EFFORT)
        model = BY_ID.get(ALIASES.get(name, name))
    level = EFFORTS.get(effort or DEFAULT_EFFORT, EFFORTS[DEFAULT_EFFORT])
    routing: dict = {"max_tokens": level["max_tokens"]}
    if level["complexity"]:
        routing["complexity"] = level["complexity"]
    if choice.startswith("provider:"):
        routing["preferred"] = name
    elif model:
        routing["preferred"] = model["provider"]
        routing["model"] = model["id"]
    return routing
