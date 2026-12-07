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
    {"id": "claude-opus-5-5", "label": "Claude Opus 5.5", "provider": "anthropic",
     "description": "Most capable, for hard multi-step work"},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "provider": "anthropic",
     "description": "Smart and quick, right for most tasks"},
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5", "provider": "anthropic",
     "description": "Fastest, for quick and simple tasks"},
    {"id": "gpt-6.2-astra", "label": "GPT-6.2 Astra", "provider": "openai",
     "description": "OpenAI's frontier model for complex work"},
    {"id": "gpt-6.2-sol", "label": "GPT-6.2 Sol", "provider": "openai",
     "description": "OpenAI's efficient model for everyday work"},
    {"id": "gemini-4-argon", "label": "Gemini 4 Argon", "provider": "gemini",
     "description": "Google's most capable model"},
    {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash", "provider": "gemini",
     "description": "Google's fast model for agents"},
    {"id": "grok-4.6", "label": "Grok 4.6", "provider": "xai",
     "description": "xAI's flagship for code and agents"},
]
BY_ID = {m["id"]: m for m in MODELS}
DEFAULT_MODEL = "claude-sonnet-5-5"
PROVIDER_NAMES = {"anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Google", "xai": "xAI"}

# Earlier names for the same choices.
ALIASES = {"saker-max": "claude-opus-5-5", "saker": "claude-sonnet-5-5", "saker-swift": "claude-haiku-5-5",
           "gpt-6.1-terra": "gpt-6.2-sol"}
# Providers Work tasks can run on today. Others stay listed, locked, until they're connected.
TASK_PROVIDERS = {"anthropic", "openai"}

EFFORTS = {
    "low": {"label": "Low", "description": "Short and quick", "max_tokens": 2048, "complexity": "simple"},
    "medium": {"label": "Medium", "description": "Balanced depth and speed", "max_tokens": 4096, "complexity": None},
    "high": {"label": "High", "description": "Thinks harder, writes more", "max_tokens": 8192, "complexity": "complex"},
    "max": {"label": "Max", "description": "Deepest work, slowest", "max_tokens": 16000, "complexity": "complex"},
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
        configured = m["provider"] in providers
        priced = f"{m['provider']}:{m['id']}" in ceilings
        runs = m["provider"] in TASK_PROVIDERS
        models.append({
            "id": m["id"], "label": m["label"], "description": m["description"],
            "provider": m["provider"], "provider_name": PROVIDER_NAMES[m["provider"]],
            "available": configured and priced and runs,
            "reason": None if configured and priced and runs else (
                "Coming soon to Work tasks" if not runs else
                "Not connected on this server" if not configured else "Not set up for tasks yet"),
        })
    efforts = [{"id": key, "label": e["label"], "description": e["description"]} for key, e in EFFORTS.items()]
    return {"models": models, "efforts": efforts, "default_model": DEFAULT_MODEL, "default_effort": DEFAULT_EFFORT}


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
        return {}
    if choice == "fast":
        return {"complexity": "simple"}
    if choice == "thorough":
        return {"complexity": "complex"}
    if choice.startswith("provider:"):
        name, _, effort = choice[len("provider:"):].partition(":")
        model = None
    else:
        name, _, effort = choice.partition(":")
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
