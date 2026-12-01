from __future__ import annotations

from typing import Any

from app.models import PlanTier

# Backend source of truth. UI must not invent prices or feature claims.
PLAN_CATALOG: dict[str, dict[str, Any]] = {
    "free": {
        "code": "free",
        "name": "Free",
        "audience": "individual",
        "tagline": "Try Saker Code Agent, IDE, and desktop with limited usage",
        "price_month_cents": 0,
        "price_year_cents": 0,
        "monthly_credits": 50_000,
        "concurrent_tasks": 1,
        "projects": 3,
        "models": ["fast"],
        "third_party_models": False,
        "cloud_agents": False,
        "github": False,
        "skills": True,
        "marketplace": "browse",
        "team_admin": False,
        "sso": False,
        "highlights": [
            "Limited Agent + Chat usage",
            "Saker Code IDE (browser)",
            "Desktop app access (when installer verified)",
            "Personal skills & project rules",
            "Browse marketplace (install limited)",
        ],
        "recommended": False,
    },
    "pro": {
        "code": "pro",
        "name": "Pro",
        "audience": "individual",
        "tagline": "For individual developers shipping every week",
        "price_month_cents": 2000,
        "price_year_cents": 19200,
        "monthly_credits": 500_000,
        "concurrent_tasks": 3,
        "projects": 50,
        "models": ["fast", "coding", "general"],
        "third_party_models": True,
        "cloud_agents": True,
        "github": True,
        "skills": True,
        "marketplace": "install",
        "team_admin": False,
        "sso": False,
        "highlights": [
            "Larger monthly credit pool",
            "Cloud autonomous agents (browser-independent)",
            "Multi-model gateway (when providers configured)",
            "GitHub connect & import",
            "Skills, rules, and marketplace installs",
            "Credit top-ups when billing is configured",
        ],
        "recommended": True,
    },
    "max": {
        "code": "max",
        "name": "Max",
        "audience": "individual",
        "tagline": "For all-day agent work across projects",
        "price_month_cents": 10000,
        "price_year_cents": 96000,
        "monthly_credits": 2_000_000,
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
            "$100/mo — high concurrent cloud agents",
            "Frontier models (Grok 4.7, GPT-6, Opus 5.5, Fable 5.2, Gemini 4 Argon)",
            "Longer execution limits + priority queue",
            "Full marketplace, skills, and MCP",
        ],
        "recommended": False,
    },
    "ultra": {
        "code": "ultra",
        "name": "Ultra",
        "audience": "individual",
        "tagline": "Maximum intensity for power users",
        "price_month_cents": 20000,
        "price_year_cents": 192000,
        "monthly_credits": 8_000_000,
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
            "$200/mo — maximum agent concurrency",
            "Earliest access to new frontier models",
            "Highest credit pool + spend caps",
            "Priority support lane when hosted",
        ],
        "recommended": False,
    },
    "team": {
        "code": "team",
        "name": "Team",
        "audience": "business",
        "tagline": "Shared workspaces for engineering teams",
        "price_month_cents": 4000,
        "price_year_cents": 38400,
        "monthly_credits": 750_000,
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
            "Per-seat billing",
            "Centralized admin & usage analytics",
            "Shared projects and team marketplace",
            "Team rules, skills, and MCP policies",
            "SSO readiness (SAML/OIDC when configured)",
        ],
        "recommended": False,
        "per_seat": True,
    },
    "enterprise": {
        "code": "enterprise",
        "name": "Enterprise",
        "audience": "business",
        "tagline": "Security, compliance controls, and custom limits",
        "price_month_cents": None,
        "price_year_cents": None,
        "monthly_credits": None,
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
            "Custom credit pools & spend controls",
            "SCIM readiness, audit logs, invoice/PO billing",
            "Repository, model, and MCP access controls",
            "Custom retention & network policies",
            "Dedicated support & SLA options (contracted)",
        ],
        "recommended": False,
        "contact_sales": True,
    },
}

FEATURE_MATRIX: list[dict[str, Any]] = [
    {"group": "Usage", "feature": "Monthly credits", "free": "50k", "pro": "500k", "max": "2M", "ultra": "8M", "team": "750k / seat", "enterprise": "Custom / pooled"},
    {"group": "Usage", "feature": "Price (monthly)", "free": "$0", "pro": "$20", "max": "$100", "ultra": "$200", "team": "$40 / seat", "enterprise": "Custom"},
    {"group": "Usage", "feature": "Concurrent cloud agents", "free": "1", "pro": "3", "max": "8", "ultra": "16", "team": "5 / seat pool", "enterprise": "Custom"},
    {"group": "Agent", "feature": "Saker Code Agent (autonomous)", "free": "Limited", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Agent", "feature": "Browser-independent cloud tasks", "free": "—", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Agent", "feature": "Pause / resume / cancel / leases", "free": "Yes", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Agent", "feature": "Checkpoints & approvals", "free": "Yes", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "IDE", "feature": "Saker Code IDE (Monaco)", "free": "Yes", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "IDE", "feature": "Sidebar agent (shared engine)", "free": "Limited", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "IDE", "feature": "Ask / Plan / Agent / Debug modes", "free": "Yes", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Models", "feature": "Frontier models (Grok 4.7 / GPT-6 / Opus / Fable / Gemini 4)", "free": "Limited", "pro": "Yes*", "max": "Yes*", "ultra": "Yes*", "team": "Yes*", "enterprise": "Yes*"},
    {"group": "Models", "feature": "Model-aware credit rates", "free": "Yes", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Customize", "feature": "Project rules (.kernel/rules.md)", "free": "Yes", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Customize", "feature": "Skills (SKILL.md)", "free": "Personal", "pro": "Personal+project", "max": "Full", "ultra": "Full", "team": "Team skills", "enterprise": "Org-managed"},
    {"group": "Customize", "feature": "Marketplace plugins", "free": "Browse", "pro": "Install", "max": "Install", "ultra": "Install", "team": "Team marketplace", "enterprise": "Allowlists"},
    {"group": "Customize", "feature": "MCP connectors", "free": "—", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Policy-controlled", "enterprise": "Policy-controlled"},
    {"group": "GitHub", "feature": "OAuth connect & import", "free": "—", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Desktop", "feature": "Windows / macOS / Linux apps", "free": "When published", "pro": "When published", "max": "When published", "ultra": "When published", "team": "When published", "enterprise": "When published"},
    {"group": "Business", "feature": "Centralized billing & admin", "free": "—", "pro": "—", "max": "—", "ultra": "—", "team": "Yes", "enterprise": "Yes"},
    {"group": "Business", "feature": "SSO (SAML/OIDC)", "free": "—", "pro": "—", "max": "—", "ultra": "—", "team": "Ready", "enterprise": "Yes"},
    {"group": "Business", "feature": "SCIM / audit logs / invoice", "free": "—", "pro": "—", "max": "—", "ultra": "—", "team": "—", "enterprise": "Yes"},
    {"group": "Security", "feature": "Sandbox fail-closed", "free": "Yes", "pro": "Yes", "max": "Yes", "ultra": "Yes", "team": "Yes", "enterprise": "Yes"},
]

PRICING_FAQ: list[dict[str, str]] = [
    {
        "q": "What is the right plan for me?",
        "a": "Free to evaluate. Pro for weekly individual shipping. Max for all-day agent work. Team for shared engineering orgs. Enterprise when you need SSO, SCIM, invoices, and custom limits.",
    },
    {
        "q": "How do Individual and Business plans differ?",
        "a": "Individual plans (Free, Pro, Max) are single-user credit wallets. Business plans (Team, Enterprise) add seats, admin, shared projects, team marketplace, and security controls.",
    },
    {
        "q": "How do usage and credits work?",
        "a": "Each plan grants monthly credits. Model calls and agent runs debit the ledger using model-aware rates after real provider/tool results. Unused monthly grants do not roll over by default. Top-ups require a configured payment provider.",
    },
    {
        "q": "What happens when credits run out?",
        "a": "New billable model/agent usage is blocked until the period resets, you upgrade, or you purchase credits when billing is configured. Failed provider calls are not silently charged.",
    },
    {
        "q": "Which models are included?",
        "a": "Availability depends on plan and server-side provider credentials. Unconfigured providers stay marked unavailable — Saker never pretends a model is connected.",
    },
    {
        "q": "Is checkout available now?",
        "a": "Checkout is fail-closed until BILLING_PROVIDER and merchant credentials are configured for Falcon, the company behind Saker. Plan prices still display from the backend catalog.",
    },
    {
        "q": "Are prices inclusive of taxes?",
        "a": "Listed prices exclude applicable taxes. Final tax handling depends on the payment provider configuration.",
    },
    {
        "q": "Can I cancel or change plans?",
        "a": "Yes. Self-serve changes apply when billing is live. Until then, development environments may use the explicit non-production plan switcher only.",
    },
    {
        "q": "How does Saker use my code?",
        "a": "Enable privacy mode in settings. Secrets and provider keys never ship to the browser or desktop bundle. See Security documentation.",
    },
    {
        "q": "Where do I download desktop apps?",
        "a": "The Download page lists only verified release artifacts with checksums. Buttons stay disabled until a build is published — no placeholder installers.",
    },
]

MODEL_CREDIT_RATES: dict[str, dict[str, int]] = {
    "default": {"in_per_1k": 2, "out_per_1k": 6},
    "openai:gpt-4o-mini": {"in_per_1k": 1, "out_per_1k": 3},
    "openai:gpt-4o": {"in_per_1k": 4, "out_per_1k": 12},
    "openai:gpt-6.2-astra": {"in_per_1k": 8, "out_per_1k": 40},
    "openai:gpt-6.2-sol": {"in_per_1k": 2, "out_per_1k": 10},
    "anthropic:claude-opus-5-5": {"in_per_1k": 4, "out_per_1k": 20},
    "anthropic:claude-sonnet-5-5": {"in_per_1k": 2, "out_per_1k": 10},
    "anthropic:claude-fable-5-2": {"in_per_1k": 8, "out_per_1k": 40},
    "anthropic:claude-sonnet-4-5-20250929": {"in_per_1k": 3, "out_per_1k": 15},
    "google:gemini-4-carbon": {"in_per_1k": 4, "out_per_1k": 20},
    "google:gemini-4-neon": {"in_per_1k": 2, "out_per_1k": 10},
    "google:gemini-4-hydrogen": {"in_per_1k": 1, "out_per_1k": 5},
    "google:gemini-4-argon": {"in_per_1k": 2, "out_per_1k": 10},
    "google:gemini-2.5-pro": {"in_per_1k": 2, "out_per_1k": 10},
    "xai:grok-4.7": {"in_per_1k": 2, "out_per_1k": 6},
}


def list_plans(audience: str | None = None) -> list[dict[str, Any]]:
    plans = [dict(PLAN_CATALOG[k]) for k in ("free", "pro", "max", "ultra", "team", "enterprise")]
    if audience in {"individual", "business"}:
        plans = [p for p in plans if p.get("audience") == audience]
    return plans


def pricing_payload() -> dict[str, Any]:
    return {
        "plans": list_plans(),
        "individuals": list_plans("individual"),
        "business": list_plans("business"),
        "matrix": FEATURE_MATRIX,
        "faq": PRICING_FAQ,
        "currency": "usd",
        "notes": [
            "Prices exclude tax.",
            "Credits debit only after verified usage.",
            "Checkout remains unavailable until a payment provider is configured.",
            "Desktop downloads appear only for verified artifacts.",
        ],
    }


def monthly_credits_for(plan: PlanTier) -> int:
    entry = PLAN_CATALOG.get(plan.value) or PLAN_CATALOG["free"]
    return int(entry.get("monthly_credits") or 50_000)


def estimate_credits(model_id: str, tokens_in: int, tokens_out: int) -> int:
    rates = MODEL_CREDIT_RATES.get(model_id) or MODEL_CREDIT_RATES["default"]
    return max(
        1,
        (tokens_in * rates["in_per_1k"] + tokens_out * rates["out_per_1k"] + 999) // 1000,
    )
