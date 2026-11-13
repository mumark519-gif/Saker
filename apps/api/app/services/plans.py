from __future__ import annotations

from typing import Any

from app.models import PlanTier

# Backend source of truth for commercial display. UI must not invent prices.
PLAN_CATALOG: dict[str, dict[str, Any]] = {
    "free": {
        "code": "free",
        "name": "Free",
        "tagline": "Try Kernel AI",
        "price_month_cents": 0,
        "price_year_cents": 0,
        "monthly_credits": 50_000,
        "concurrent_tasks": 1,
        "projects": 3,
        "models": ["fast"],
        "highlights": ["Limited AI coding", "1 concurrent agent", "Basic IDE", "Desktop access"],
        "recommended": False,
    },
    "pro": {
        "code": "pro",
        "name": "Pro",
        "tagline": "For individual developers",
        "price_month_cents": 2000,
        "price_year_cents": 19200,
        "monthly_credits": 500_000,
        "concurrent_tasks": 3,
        "projects": 50,
        "models": ["fast", "coding", "general"],
        "highlights": ["Larger credit pool", "GitHub integration", "Advanced models", "Credit top-ups"],
        "recommended": True,
    },
    "max": {
        "code": "max",
        "name": "Max",
        "tagline": "Intensive agent workflows",
        "price_month_cents": 6000,
        "price_year_cents": 57600,
        "monthly_credits": 2_000_000,
        "concurrent_tasks": 8,
        "projects": 200,
        "models": ["fast", "coding", "general", "reasoning", "agent"],
        "highlights": ["High concurrency", "Long-running agents", "Priority queue", "Premium support"],
        "recommended": False,
    },
    "team": {
        "code": "team",
        "name": "Team",
        "tagline": "For development teams",
        "price_month_cents": 4000,
        "price_year_cents": 38400,
        "monthly_credits": 750_000,
        "concurrent_tasks": 5,
        "projects": 200,
        "models": ["fast", "coding", "general", "reasoning"],
        "highlights": ["Per-seat billing", "Shared workspaces", "Admin controls", "Usage analytics"],
        "recommended": False,
        "per_seat": True,
    },
    "enterprise": {
        "code": "enterprise",
        "name": "Enterprise",
        "tagline": "Custom for organizations",
        "price_month_cents": None,
        "price_year_cents": None,
        "monthly_credits": None,
        "concurrent_tasks": 25,
        "projects": 10_000,
        "models": ["all"],
        "highlights": ["Custom limits", "SSO readiness", "Audit logs", "Invoice billing"],
        "recommended": False,
        "contact_sales": True,
    },
}

# Credits per 1k tokens (input/output). Adjustable without frontend changes.
MODEL_CREDIT_RATES: dict[str, dict[str, int]] = {
    "default": {"in_per_1k": 2, "out_per_1k": 6},
    "openai:gpt-4o-mini": {"in_per_1k": 1, "out_per_1k": 3},
    "openai:gpt-4o": {"in_per_1k": 4, "out_per_1k": 12},
    "anthropic:claude-sonnet-4-5": {"in_per_1k": 5, "out_per_1k": 15},
    "google:gemini-2.0-flash": {"in_per_1k": 1, "out_per_1k": 3},
    "xai:grok-2": {"in_per_1k": 3, "out_per_1k": 9},
}


def list_plans() -> list[dict[str, Any]]:
    return [dict(PLAN_CATALOG[k]) for k in ("free", "pro", "max", "team", "enterprise")]


def monthly_credits_for(plan: PlanTier) -> int:
    entry = PLAN_CATALOG.get(plan.value) or PLAN_CATALOG["free"]
    return int(entry.get("monthly_credits") or 50_000)


def estimate_credits(model_id: str, tokens_in: int, tokens_out: int) -> int:
    rates = MODEL_CREDIT_RATES.get(model_id) or MODEL_CREDIT_RATES["default"]
    return max(
        1,
        (tokens_in * rates["in_per_1k"] + tokens_out * rates["out_per_1k"] + 999) // 1000,
    )
