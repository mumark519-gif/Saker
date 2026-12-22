from __future__ import annotations

from datetime import datetime
from typing import Any

from app.models import PlanTier

# Backend source of truth. UI must not invent prices or feature claims.
#
# Usage works like Claude's and ChatGPT's plans: one pool shared by Saker Work and Saker Code, with a limit per
# 5-hour session and a limit per week. Usage is measured in credits (1 credit = $0.0001 at cost): model tokens at
# the model's list price, and the cloud computer at its hourly cost (settings.compute_credits_per_hour). Lighter
# models go further, and requests on your own API key don't count.
#
# Limits are sized tightly on the worst case: someone on the yearly price (2 months free) who uses the whole weekly
# limit every week. Revenue after Paddle (5% + $0.50 a payment) per month, and the most that use can cost (x 4.35 weeks):
#   Free   1.2k/week       $0    -> at most $0.52/month (the cost of a free account; low-cost models only, no computer)
#   Pro     18k/week  $15.79/mo  -> at most $7.83 (50%)
#   Max     90k/week  $79.12/mo  -> at most $39.15 (50%)
#   Ultra  180k/week $158.29/mo  -> at most $78.30 (49%)
#   Team    36k/seat  $31.62/mo  -> at most $15.66 (50%)
# The other half pays for the servers (Railway), cloud computers (E2B), email, search, storage and Free accounts, and
# leaves a profit. Most people use far less than the limit, so the real margin is higher. The session limit is a third
# of the weekly one, like Claude's.
# Test: tests/test_plan_economics.py.
PLAN_CATALOG: dict[str, dict[str, Any]] = {
    "free": {
        "code": "free",
        "name": "Free",
        "audience": "individual",
        "tagline": "Chat with Saker",
        "price_month_cents": 0,
        "price_year_cents": 0,
        "session_usage": 400,
        "weekly_usage": 1_200,
        "usage_label": "Chat",
        "purchasable": False,
        "concurrent_tasks": 1,
        "projects": 3,
        "models": ["fast", "coding", "general"],
        "third_party_models": False,
        "cloud_agents": True,
        "github": True,
        "skills": True,
        "marketplace": "browse",
        "team_admin": False,
        "sso": False,
        "highlights": [
            "Chat with Saker on the web and on your phone",
            "Writing, analysis, planning and coding help",
            "Web search with sources",
            "Understands the files and images you share",
        ],
        "recommended": False,
    },
    "pro": {
        "code": "pro",
        "name": "Pro",
        "audience": "individual",
        "tagline": "Saker does the work for you",
        "price_month_cents": 2000,
        "price_year_cents": 20000,
        "session_usage": 6_000,
        "weekly_usage": 18_000,
        "usage_label": "Pro",
        "concurrent_tasks": 3,
        "projects": 50,
        "models": ["fast", "coding", "general", "reasoning"],
        "third_party_models": True,
        "cloud_agents": True,
        "github": True,
        "skills": True,
        "marketplace": "install",
        "team_admin": False,
        "sso": False,
        "highlights": [
            "Everything in Free",
            "Saker works on its own computer and browser, and you can watch or take over",
            "Real documents, spreadsheets, decks and websites, ready to use",
            "Coding agents that edit, test and open pull requests",
            "Gmail, Calendar and Drive, always with your approval",
            "Scheduled tasks and Guardians that keep things running",
            "Claude Opus and Sonnet, GPT-6.2 Sol, Gemini and your own API keys",
        ],
        "recommended": True,
    },
    "max": {
        "code": "max",
        "name": "Max",
        "audience": "individual",
        "tagline": "For people who rely on Saker every day",
        "price_month_cents": 10000,
        "price_year_cents": 100000,
        "session_usage": 30_000,
        "weekly_usage": 90_000,
        "usage_label": "5x Pro",
        "concurrent_tasks": 8,
        "projects": 200,
        "models": ["frontier", "agent", "reasoning", "coding"],
        "third_party_models": True,
        "cloud_agents": True,
        "github": True,
        "skills": True,
        "marketplace": "install",
        "team_admin": False,
        "sso": False,
        "highlights": [
            "Everything in Pro",
            "5x more usage than Pro",
            "Claude Fable 5.2 and GPT-6.3 Astra, our most capable models",
            "Up to 8 tasks and agents working at once",
            "Priority access when demand is high",
            "Early access to new features",
        ],
        "recommended": False,
    },
    "ultra": {
        "code": "ultra",
        "name": "Ultra",
        "audience": "individual",
        "tagline": "For people who run their work on Saker",
        "price_month_cents": 20000,
        "price_year_cents": 200000,
        "session_usage": 60_000,
        "weekly_usage": 180_000,
        "usage_label": "10x Pro",
        "concurrent_tasks": 16,
        "projects": 500,
        "models": ["frontier", "agent", "reasoning", "coding", "all"],
        "third_party_models": True,
        "cloud_agents": True,
        "github": True,
        "skills": True,
        "marketplace": "install",
        "team_admin": False,
        "sso": False,
        "highlights": [
            "Everything in Max",
            "10x more usage than Pro",
            "Up to 16 tasks and agents working at once",
            "First access to new models and features",
            "Priority support",
        ],
        "recommended": False,
    },
    "team": {
        "code": "team",
        "name": "Team",
        "audience": "business",
        "tagline": "For teams working together",
        "price_month_cents": 4000,
        "price_year_cents": 40000,
        "session_usage": 12_000,
        "weekly_usage": 36_000,
        "usage_label": "2x Pro per seat",
        "concurrent_tasks": 5,
        "projects": 200,
        "models": ["fast", "coding", "general", "reasoning"],
        "third_party_models": True,
        "cloud_agents": True,
        "github": True,
        "skills": True,
        "marketplace": "team",
        "team_admin": True,
        "sso": True,
        "highlights": [
            "Everything in Pro for every person",
            "More usage for every seat",
            "Shared projects, skills and scheduled tasks",
            "Central billing, admin, audit log and usage insights",
            "Single sign-on (SAML or OIDC)",
        ],
        "recommended": False,
        "per_seat": True,
    },
    "enterprise": {
        "code": "enterprise",
        "name": "Enterprise",
        "audience": "business",
        "tagline": "From $60 a seat, billed yearly, with custom limits",
        "price_month_cents": None,
        "price_year_cents": None,
        "session_usage": 200_000,
        "weekly_usage": 700_000,
        "usage_label": "Custom",
        "concurrent_tasks": 25,
        "projects": 10_000,
        "models": ["all"],
        "third_party_models": True,
        "cloud_agents": True,
        "github": True,
        "skills": True,
        "marketplace": "enterprise",
        "team_admin": True,
        "sso": True,
        "highlights": [
            "Custom usage limits and spend controls",
            "Require your company's own model keys",
            "User provisioning, audit logs and invoice billing",
            "Control which repositories, models and tool servers are allowed",
            "Dedicated support and an SLA",
        ],
        "recommended": False,
        "contact_sales": True,
    },
    # No longer sold. People who still have it keep their subscription with Free usage on Saker's models;
    # their own API keys stay unlimited.
    "key": {
        "code": "key",
        "name": "Key",
        "audience": "individual",
        "tagline": "Your own API key",
        "price_month_cents": 900,
        "price_year_cents": 9000,
        "session_usage": 400,
        "weekly_usage": 1_200,
        "usage_label": "Your own key",
        "purchasable": False,
        "legacy": True,
        "concurrent_tasks": 3,
        "projects": 50,
        "models": ["fast", "coding", "general", "reasoning", "frontier"],
        "third_party_models": True,
        "cloud_agents": True,
        "github": True,
        "skills": True,
        "marketplace": "install",
        "team_admin": False,
        "sso": False,
        "highlights": [],
        "recommended": False,
    },
}

_PLANS = ("free", "pro", "max", "ultra", "team", "enterprise")


def _row(group: str, feature: str, **values: str) -> dict[str, str]:
    return {"group": group, "feature": feature, **values}


FEATURE_MATRIX: list[dict[str, Any]] = [
    _row("Plan", "Price (monthly)", free="$0", pro="$20", max="$100", ultra="$200", team="$40 / seat", enterprise="From $60 / seat"),
    _row("Plan", "Included usage", free="Free", pro="Pro", max="5x Pro", ultra="10x Pro", team="2x Pro / seat", enterprise="Custom"),
    _row("Plan", "One plan for Saker Work and Saker Code", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Plan", "Tasks and agents at once", free="—", pro="3", max="8", ultra="16", team="5", enterprise="Custom"),
    _row("Chat", "Writing, analysis, planning and coding help", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Chat", "Web search with sources", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Chat", "Understands your files and images", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Saker does the work", "Its own computer and browser, live, and you can take over", free="—", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Saker does the work", "Real documents, spreadsheets, decks and websites", free="—", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Saker does the work", "Gmail, Calendar and Drive, with your approval", free="—", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Saker does the work", "Scheduled tasks and Guardians", free="—", pro="Yes", max="Yes", ultra="Yes", team="Shared", enterprise="Shared"),
    _row("Saker Code", "Coding agents that edit, run and test", free="—", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Saker Code", "Agents keep working after you close the tab", free="—", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Saker Code", "GitHub and pull requests", free="—", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Saker Code", "Saker Editor, the desktop app for Windows, macOS and Linux", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Models", "Claude Sonnet and Haiku, GPT-6.2 Sol, Gemini 4 Neon and Hydrogen", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Models", "Claude Opus 5.6 and Gemini 4 Carbon", free="—", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Models", "Claude Fable 5.2 and GPT-6.3 Astra", free="—", pro="—", max="Yes", ultra="Yes", team="—", enterprise="Yes"),
    _row("Models", "Use your own API keys", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Customize", "Memory, skills and project rules", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Team skills", enterprise="Org-managed"),
    _row("Customize", "MCP tool servers", free="—", pro="Yes", max="Yes", ultra="Yes", team="Policy-controlled", enterprise="Policy-controlled"),
    _row("Business", "Central billing and admin", free="—", pro="—", max="—", ultra="—", team="Yes", enterprise="Yes"),
    _row("Business", "Single sign-on (SAML or OIDC)", free="—", pro="—", max="—", ultra="—", team="Yes", enterprise="Yes"),
    _row("Business", "SCIM, audit logs and invoices", free="—", pro="—", max="—", ultra="—", team="—", enterprise="Yes"),
    _row("Security", "Your work is never used to train models", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
    _row("Security", "Tests run in isolated sandboxes", free="Yes", pro="Yes", max="Yes", ultra="Yes", team="Yes", enterprise="Yes"),
]

PRICING_FAQ: list[dict[str, str]] = [
    {
        "q": "How do usage limits work?",
        "a": "Like Claude and ChatGPT. Your plan has a limit for each 5-hour session and a limit for the week. A session starts with your first message and resets 5 hours later. The weekly limit resets 7 days after it started. Settings shows how much of each you've used and when it resets.",
    },
    {
        "q": "Does one plan cover both products?",
        "a": "Yes. Saker Work and Saker Code share one pool of usage, so you can spend it on whichever you need that day.",
    },
    {
        "q": "What uses more of my limit?",
        "a": "Usage follows what the work really costs. Long tasks, big files, many web pages and the most capable models (Claude Fable, GPT-6.3 Astra, Claude Opus) use more. Lighter models like Claude Haiku and GPT-6.2 Sol go much further. Failed requests at the model provider are never counted.",
    },
    {
        "q": "What happens when I reach a limit?",
        "a": "Saker tells you when you're getting close, and when you reach a limit it shows the exact time it resets. Tasks already running finish the step they're on. You can wait, upgrade, or use your own API key.",
    },
    {
        "q": "Can I use my own API key?",
        "a": "Yes, on every plan. Add your Anthropic, OpenAI or Google key in Settings. Requests on your key don't count toward your limits; you pay the provider directly.",
    },
    {
        "q": "Which plan is right for me?",
        "a": "Free to chat with Saker. Pro when you want Saker to do the work for you. Max if you use Saker heavily every day, with 5x Pro's usage. Ultra for running Saker all day, with 10x Pro's usage. Team for shared workspaces, and Enterprise for single sign-on, invoices and custom limits.",
    },
    {
        "q": "Is there a yearly discount?",
        "a": "Yes. Pay yearly and get two months free.",
    },
    {
        "q": "Are prices inclusive of taxes?",
        "a": "Prices exclude taxes. Applicable sales tax or VAT is added at checkout.",
    },
    {
        "q": "Can I cancel or change plans?",
        "a": "Yes, any time from Settings. An upgrade applies right away. Cancelling stops the next renewal and you keep your plan until the period ends.",
    },
    {
        "q": "How does Saker use my data?",
        "a": "Your work and code are never used to train models. Tests run in isolated sandboxes, and your keys are encrypted and never sent to the browser.",
    },
    {
        "q": "Is there a desktop app?",
        "a": "Yes. Saker Editor is a desktop app for Windows, macOS and Linux; download it from the Download page. Chat, background agents and Saker Work run in your browser.",
    },
]

# The pricing ideas Saker leads with. Each one must stay true in code (services/usage_limits.py).
PRICING_PROMISES: list[dict[str, str]] = [
    {
        "id": "one-pool",
        "title": "One plan, both products",
        "text": "Saker Work and Saker Code share one pool of usage that resets every 5 hours, with a weekly limit, just like the AI tools you already know.",
    },
    {
        "id": "fair-usage",
        "title": "Usage follows the real cost",
        "text": "Lighter models stretch your limits further, provider errors are never counted, and requests on your own API key don't count at all.",
    },
]

# 1 credit = $0.0001 of the model's list price, so 10,000 credits = $1 of model use.
# Credits per 1k tokens = 10 x the provider's $ per 1M tokens. Keep these at list price:
# included credits are sized so no plan loses money even when fully used.
CREDITS_PER_DOLLAR = 10_000
# The most capable (and most expensive) models are on Max and above only. On other plans they show locked,
# unless the person uses their own API key for that provider (then Saker pays nothing for them).
MAX_ONLY_MODELS = {"anthropic:claude-fable-5-2", "openai:gpt-6.3-astra"}
TOP_MODEL_PLANS = {"max", "ultra", "enterprise"}
MAX_ONLY_MESSAGE = "{name} is on the Max plan and above. Pick another model, or switch to Max."
# Free keeps to the low-cost everyday and fast models. Opus, Gemini Carbon, Grok and anything unknown are on Pro
# and above (or free with the person's own API key for that provider).
FREE_MODELS = {
    "anthropic:claude-sonnet-5-6", "anthropic:claude-haiku-5-5", "openai:gpt-6-luna", "openai:gpt-6.2-sol",
    "openai:gpt-4o-mini",
    "google:gemini-4-neon", "google:gemini-4-hydrogen",
}
PRO_ONLY_MESSAGE = "{name} is on the Pro plan and above. Pick another model, or switch to Pro."


def plan_allows(model_id: str | None, plan: str | None) -> bool:
    """False when this model is on Max and above only and the plan is below that, or when the plan is Free and the
    model isn't one of Free's low-cost models."""
    from app.ai.registry import RENAMED

    model_id = RENAMED.get(model_id or "", model_id)
    plan = str(plan or "free")
    if plan in {"free", "key"} and model_id not in FREE_MODELS:
        return False
    return not (model_id in MAX_ONLY_MODELS and plan not in TOP_MODEL_PLANS)


def locked_message(model_id: str | None, name: str) -> str:
    """What to tell someone whose plan doesn't include this model."""
    from app.ai.registry import RENAMED

    model_id = RENAMED.get(model_id or "", model_id)
    return (MAX_ONLY_MESSAGE if model_id in MAX_ONLY_MODELS else PRO_ONLY_MESSAGE).format(name=name)


def needs_extra_usage(model_id: str | None, plan: str | None) -> bool:
    """No model runs on extra usage only any more (Max-only models are locked instead). Kept for older callers."""
    return False


def usage_weight(model_id: str) -> float | None:
    """How fast a model uses the limits compared with the everyday models (GPT-6.2 Sol, Claude Sonnet = 1)."""
    rate = MODEL_CREDIT_RATES.get(model_id)
    base = MODEL_CREDIT_RATES.get("openai:gpt-6.2-sol")
    if not rate or not base:
        return None
    return round((rate["in_per_1k"] + rate["out_per_1k"]) / (base["in_per_1k"] + base["out_per_1k"]), 2)
MODEL_CREDIT_RATES: dict[str, dict[str, int]] = {
    # Unknown models are billed like a frontier model so a missing entry can't lose money.
    "default": {"in_per_1k": 40, "out_per_1k": 200},
    "openai:gpt-4o-mini": {"in_per_1k": 2, "out_per_1k": 6},
    "openai:gpt-4o": {"in_per_1k": 25, "out_per_1k": 100},
    "openai:gpt-6.3-astra": {"in_per_1k": 80, "out_per_1k": 400},  # $8 / $40 per million
    "openai:gpt-6.2-astra": {"in_per_1k": 80, "out_per_1k": 400},
    "openai:gpt-6.2-sol": {"in_per_1k": 20, "out_per_1k": 100},
    "openai:gpt-6-luna": {"in_per_1k": 2, "out_per_1k": 8},  # $0.10 / $0.50, billed at its long-prompt $0.20 / $0.75
    "anthropic:claude-opus-5-6": {"in_per_1k": 40, "out_per_1k": 200},
    "anthropic:claude-sonnet-5-6": {"in_per_1k": 20, "out_per_1k": 100},
    "anthropic:claude-haiku-5-5": {"in_per_1k": 5, "out_per_1k": 25},
    "anthropic:claude-fable-5-2": {"in_per_1k": 80, "out_per_1k": 400},
    "anthropic:claude-sonnet-4-5-20250929": {"in_per_1k": 30, "out_per_1k": 150},
    "google:gemini-4-carbon": {"in_per_1k": 40, "out_per_1k": 200},
    "google:gemini-4-argon": {"in_per_1k": 40, "out_per_1k": 200},
    "google:gemini-4-neon": {"in_per_1k": 30, "out_per_1k": 150},  # $3 / $15 per million
    "google:gemini-4-hydrogen": {"in_per_1k": 15, "out_per_1k": 75},  # $1.50 / $7.50 per million
    "google:gemini-2.5-pro": {"in_per_1k": 13, "out_per_1k": 100},
    "xai:grok-4.7": {"in_per_1k": 44, "out_per_1k": 132},  # xAI list $2.20 / $6.60, billed at its long-context $4.40 / $13.20
}


def list_plans(audience: str | None = None) -> list[dict[str, Any]]:
    plans = [dict(PLAN_CATALOG[k]) for k in _PLANS]
    if audience in {"individual", "business"}:
        plans = [p for p in plans if p.get("audience") == audience]
    return plans


def _offered_features() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """The matrix and FAQ, without rows for things this deployment doesn't offer.

    The desktop app is listed only when its downloads are published (DESKTOP_APP_AVAILABLE),
    and test sandboxes only when Saker Code can run them (SANDBOX_ENABLED).
    """
    from app.config import get_settings

    settings = get_settings()
    hidden: set[str] = set()
    if not settings.desktop_app_available:
        hidden |= {"Saker Editor, the desktop app for Windows, macOS and Linux", "Is there a desktop app?"}
    if not settings.sandbox_enabled:
        hidden.add("Tests run in isolated sandboxes")
    matrix = [row for row in FEATURE_MATRIX if row["feature"] not in hidden]
    faq = []
    for item in PRICING_FAQ:
        if item["q"] in hidden:
            continue
        if item["q"] == "How does Saker use my data?" and not settings.sandbox_enabled:
            item = {**item, "a": "Your work and code are never used to train models, and your keys are encrypted and never sent to the browser."}
        faq.append(item)
    return matrix, faq


def pricing_payload() -> dict[str, Any]:
    matrix, faq = _offered_features()
    return {
        "plans": list_plans(),
        "individuals": list_plans("individual"),
        "business": list_plans("business"),
        "matrix": matrix,
        "faq": faq,
        "currency": "usd",
        "promises": PRICING_PROMISES,
        "notes": ["Prices exclude tax."],
    }


def trial_ends_at(user) -> datetime | None:
    """Saker has a Free plan instead of a trial now; kept so older callers keep working."""
    return None


def trial_active(user, now: datetime | None = None) -> bool:
    return False


def usage_limits_for(plan: PlanTier) -> tuple[int, int]:
    """(5-hour session limit, weekly limit) in credits."""
    entry = PLAN_CATALOG.get(plan.value) or PLAN_CATALOG["free"]
    return int(entry["session_usage"]), int(entry["weekly_usage"])


def estimate_credits(model_id: str, tokens_in: int, tokens_out: int) -> int:
    from app.ai.registry import RENAMED

    # A saved choice with an earlier name costs what the model it now runs on costs.
    rates = (MODEL_CREDIT_RATES.get(model_id) or MODEL_CREDIT_RATES.get(RENAMED.get(model_id, model_id))
             or MODEL_CREDIT_RATES["default"])
    return max(
        1,
        (tokens_in * rates["in_per_1k"] + tokens_out * rates["out_per_1k"] + 999) // 1000,
    )
