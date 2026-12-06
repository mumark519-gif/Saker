"""Models and effort levels offered in the Saker message bar.

A choice is sent as ``"<model>:<effort>"`` (for example ``"saker:high"``).
Saker's own tiers map to specific frontier models; other providers appear when
their key is configured. Effort sets how much the model may write per step and
how hard the router leans toward stronger reasoning. Older choices (``auto``,
``fast``, ``thorough``, ``provider:<name>``) are still accepted.
"""
from __future__ import annotations

TIERS = {
    "saker-max": {"label": "Saker Max", "description": "Most capable, for hard multi-step work",
                  "provider": "anthropic", "model": "claude-opus-5-5"},
    "saker": {"label": "Saker", "description": "Smart and quick, right for most tasks",
              "provider": "anthropic", "model": "claude-sonnet-5-5"},
    "saker-swift": {"label": "Saker Swift", "description": "Fastest, for quick and simple tasks",
                    "provider": "anthropic", "model": "claude-haiku-5-5"},
}
DEFAULT_MODEL = "saker"

PROVIDER_LABELS = {
    "openai": ("GPT", "OpenAI"),
    "gemini": ("Gemini", "Google"),
    "xai": ("Grok", "xAI"),
}

EFFORTS = {
    "low": {"label": "Low", "description": "Short and quick", "max_tokens": 1200, "complexity": "simple"},
    "medium": {"label": "Medium", "description": "Balanced depth and speed", "max_tokens": 2048, "complexity": None},
    "high": {"label": "High", "description": "Thinks harder, writes more", "max_tokens": 3072, "complexity": "complex"},
    "max": {"label": "Max", "description": "Deepest work, slowest", "max_tokens": 4096, "complexity": "complex"},
}
DEFAULT_EFFORT = "medium"

LEGACY = {"auto", "fast", "thorough"}


def _available() -> set[str]:
    from app.intelligence.model_router import model_router

    try:
        return set(model_router.available())
    except Exception:  # noqa: BLE001 - listing choices must never fail the page
        return set()


def list_choices() -> dict:
    available = _available()
    models = [
        {"id": key, "label": tier["label"], "description": tier["description"],
         "available": tier["provider"] in available, "group": "saker"}
        for key, tier in TIERS.items()
    ] + [
        {"id": f"provider:{key}", "label": label, "description": f"{company}'s model",
         "available": key in available, "group": "more"}
        for key, (label, company) in PROVIDER_LABELS.items()
    ]
    efforts = [{"id": key, "label": e["label"], "description": e["description"]} for key, e in EFFORTS.items()]
    return {"models": models, "efforts": efforts, "default_model": DEFAULT_MODEL, "default_effort": DEFAULT_EFFORT}


def validate_choice(choice: str) -> str:
    if choice in LEGACY:
        return choice
    model, _, effort = choice.partition(":")
    if choice.startswith("provider:"):
        name, _, effort = choice[len("provider:"):].partition(":")
        model = f"provider:{name}"
        if name not in PROVIDER_LABELS and name != "anthropic":
            raise ValueError("Unknown model choice.")
    elif model not in TIERS:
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
        rest = choice[len("provider:"):]
        name, _, effort = rest.partition(":")
    else:
        name, _, effort = choice.partition(":")
    level = EFFORTS.get(effort or DEFAULT_EFFORT, EFFORTS[DEFAULT_EFFORT])
    routing: dict = {"max_tokens": level["max_tokens"]}
    if level["complexity"]:
        routing["complexity"] = level["complexity"]
    if choice.startswith("provider:"):
        routing["preferred"] = name
    elif name in TIERS:
        routing["preferred"] = TIERS[name]["provider"]
        routing["model"] = TIERS[name]["model"]
    return routing
