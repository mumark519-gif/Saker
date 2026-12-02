"""Model choices offered in the Saker Work message bar.

Auto lets Saker route each step. Fast and Thorough steer the router toward
quicker or stronger models. A provider choice asks for that provider when it
is configured; if it isn't, the router falls back to its normal policy.
"""
from __future__ import annotations

PROVIDER_LABELS = {
    "anthropic": ("Claude", "Anthropic"),
    "openai": ("GPT", "OpenAI"),
    "gemini": ("Gemini", "Google"),
    "xai": ("Grok", "xAI"),
}

BASE_CHOICES = [
    {"id": "auto", "label": "Auto", "description": "Saker picks the best model for each step"},
    {"id": "fast", "label": "Fast", "description": "Quicker answers for simple tasks"},
    {"id": "thorough", "label": "Thorough", "description": "Stronger reasoning for complex work"},
]


def list_choices() -> list[dict]:
    from app.intelligence.model_router import model_router

    try:
        available = set(model_router.available())
    except Exception:  # noqa: BLE001 - listing choices must never fail the page
        available = set()
    providers = [
        {"id": f"provider:{key}", "label": label, "description": f"Use {company}'s model", "available": key in available}
        for key, (label, company) in PROVIDER_LABELS.items()
    ]
    return [{**c, "available": True} for c in BASE_CHOICES] + providers


def validate_choice(choice: str) -> str:
    valid = {c["id"] for c in BASE_CHOICES} | {f"provider:{k}" for k in PROVIDER_LABELS}
    if choice not in valid:
        raise ValueError("Unknown model choice.")
    return choice
