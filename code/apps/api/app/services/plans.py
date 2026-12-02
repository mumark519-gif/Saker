from __future__ import annotations

from typing import Any

from app.models import PlanTier

# Backend source of truth. UI must not invent prices or feature claims.
PLAN_CATALOG: dict[str, dict[str, Any]] = {
    "free": {
        "code": "free",
        "work_tasks": 0,
        "name": "Free",
        "audience": "individual",
        "tagline": "Try Saker Code and explore Saker Work",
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
            "Saker Code chat and agents with monthly credits",
            "Set up Saker Work and connect Google",
            "Personal skills and project rules",
            "Works in your browser, nothing to install",
        ],
        "recommended": False,
    },
    "pro": {
        "code": "pro",
        "work_tasks": 100,
        "name": "Pro",
        "audience": "individual",
        "tagline": "For people who hand Saker real work every week",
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
            "Work and Cowork with a proof receipt on every task",
            "Routines that run on a schedule",
            "Background coding agents that keep working after you close the tab",
            "Models from Anthropic, OpenAI, Google and xAI",
            "Import from GitHub and open pull requests",
            "Skills, rules and extensions",
            "Use your own API key with no credits charged",
        ],
        "recommended": True,
    },
    "max": {
        "code": "max",
        "work_tasks": 600,
        "name": "Max",
        "audience": "individual",
        "tagline": "For heavy daily use across both products",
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
            "Six times the Pro allowance in both products",
            "Up to 8 coding agents at once",
            "Every frontier model, including Claude Opus and GPT-6.2",
            "Longer agent runs and priority queue",
            "All extensions, skills and MCP servers",
        ],
        "recommended": False,
    },
    "ultra": {
        "code": "ultra",
        "work_tasks": 600,
        "name": "Ultra",
        "audience": "individual",
        "tagline": "For power users running many agents at once",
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
            "Up to 16 agents at once",
            "Earliest access to new frontier models",
            "The largest credit pool, with spend caps",
            "Priority support",
        ],
        "recommended": False,
    },
    "team": {
        "code": "team",
        "work_tasks": 150,
        "name": "Team",
        "audience": "business",
        "tagline": "Shared workspaces for teams",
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
            "Simple per-seat billing for both products",
            "Central admin, audit log and usage analytics",
            "Shared projects, routines and proof",
            "Team rules, skills and MCP policies",
            "Single sign-on (SAML or OIDC)",
        ],
        "recommended": False,
        "per_seat": True,
    },
    "enterprise": {
        "code": "enterprise",
        "work_tasks": None,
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
            "Custom credit pools and spend controls",
            "User provisioning, audit logs and invoice billing",
            "Control which repositories, models and MCP servers are allowed",
            "Custom data retention and network policies",
            "Dedicated support and an SLA",
        ],
        "recommended": False,
        "contact_sales": True,
    },
}

FEATURE_MATRIX: list[dict[str, Any]] = [
    {"group": "Usage", "feature": "Saker Work verified tasks a month", "free": "Explore", "pro": "100", "max": "600", "team": "150 / seat", "enterprise": "Custom"},
    {"group": "Usage", "feature": "Saker Code credits a month", "free": "50k", "pro": "500k", "max": "2M", "team": "750k / seat", "enterprise": "Custom / pooled"},
    {"group": "Usage", "feature": "Price (monthly)", "free": "$0", "pro": "$20", "max": "$100", "team": "$40 / seat", "enterprise": "Custom"},
    {"group": "Usage", "feature": "Concurrent cloud agents", "free": "1", "pro": "3", "max": "8", "team": "5 / seat pool", "enterprise": "Custom"},
    {"group": "Saker Work", "feature": "Work and Cowork modes", "free": "—", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Work", "feature": "Proof receipts you can share", "free": "—", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Work", "feature": "Gmail, Calendar and Drive with approvals", "free": "Connect", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Work", "feature": "Routines on a schedule", "free": "—", "pro": "Yes", "max": "Yes", "team": "Shared", "enterprise": "Shared"},
    {"group": "Saker Code", "feature": "Coding agent", "free": "Limited", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Agents that run after you close the tab", "free": "—", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Pause, resume and cancel agents", "free": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Checkpoints and approvals", "free": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Inline edits and multi-file changes", "free": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Agent in the editor", "free": "Limited", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Ask / Plan / Agent / Debug modes", "free": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Models", "feature": "Frontier models", "free": "Limited", "pro": "Yes*", "max": "Yes*", "team": "Yes*", "enterprise": "Yes*"},
    {"group": "Models", "feature": "Model-aware credit rates", "free": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Customize", "feature": "Project rules", "free": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Customize", "feature": "Skills", "free": "Personal", "pro": "Personal+project", "max": "Full", "team": "Team skills", "enterprise": "Org-managed"},
    {"group": "Customize", "feature": "Marketplace plugins", "free": "Browse", "pro": "Install", "max": "Install", "team": "Team marketplace", "enterprise": "Allowlists"},
    {"group": "Customize", "feature": "MCP connectors", "free": "—", "pro": "Yes", "max": "Yes", "team": "Policy-controlled", "enterprise": "Policy-controlled"},
    {"group": "GitHub", "feature": "Import and pull requests", "free": "—", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Desktop app for Windows, macOS and Linux", "free": "Coming soon", "pro": "Coming soon", "max": "Coming soon", "team": "Coming soon", "enterprise": "Coming soon"},
    {"group": "Business", "feature": "Centralized billing & admin", "free": "—", "pro": "—", "max": "—", "team": "Yes", "enterprise": "Yes"},
    {"group": "Business", "feature": "SSO (SAML/OIDC)", "free": "—", "pro": "—", "max": "—", "team": "Ready", "enterprise": "Yes"},
    {"group": "Business", "feature": "SCIM / audit logs / invoice", "free": "—", "pro": "—", "max": "—", "team": "—", "enterprise": "Yes"},
    {"group": "Security", "feature": "Tests run in isolated sandboxes", "free": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
]

PRICING_FAQ: list[dict[str, str]] = [
    {
        "q": "Does one plan cover both products?",
        "a": "Yes. Every plan includes Saker Work and Saker Code. You get a monthly number of verified tasks in Saker Work and monthly credits in Saker Code, on one bill.",
    },
    {
        "q": "What is the right plan for me?",
        "a": "Start on Free to try it. Pro suits people who hand Saker real work every week, Max is for heavy daily use, Team is for shared workspaces, and Enterprise adds single sign-on, invoices and custom limits.",
    },
    {
        "q": "What counts as a verified task?",
        "a": "In Saker Work, a task counts only when it finishes with evidence for every step and passes an independent check. Tasks that fail verification, fail or are cancelled are free.",
    },
    {
        "q": "How do Individual and Business plans differ?",
        "a": "Individual plans are for one person. Business plans add seats, admin controls, shared projects and security controls.",
    },
    {
        "q": "How do Saker Code credits work?",
        "a": "Each plan includes monthly credits. Chats and agent runs use credits based on the model and how much work it does, and only after the work happens. Requests on your own API key don't use credits.",
    },
    {
        "q": "What happens when credits run out?",
        "a": "New chats and agent runs pause until your credits reset, you upgrade, or you add your own API key. Requests that fail at the provider are never charged.",
    },
    {
        "q": "Which models are included?",
        "a": "Models from Anthropic, OpenAI, Google and xAI, depending on your plan. You can also add your own key for any of them in Settings.",
    },
    {
        "q": "Do you offer a free trial?",
        "a": "The Free plan is free forever, with monthly credits. Upgrade whenever you need more.",
    },
    {
        "q": "Are prices inclusive of taxes?",
        "a": "Prices exclude taxes. Applicable sales tax or VAT is added at checkout.",
    },
    {
        "q": "Can I cancel or change plans?",
        "a": "Yes. Change or cancel any time from Settings. Cancelling stops the next renewal and you keep access until the period ends.",
    },
    {
        "q": "How does Saker use my code?",
        "a": "Your code is never used to train models. Tests run in isolated sandboxes, and your keys are encrypted and never sent to the browser.",
    },
    {
        "q": "Is there a desktop app?",
        "a": "The desktop IDE for Windows, macOS and Linux is coming soon. Signed downloads will appear on the Download page.",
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
    plans = [dict(PLAN_CATALOG[k]) for k in ("free", "pro", "max", "team", "enterprise")]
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
            "One plan covers Saker Work and Saker Code. Prices exclude tax.",
            "Credits are used only after the work happens.",
            "Bring your own API key and those requests don't use credits.",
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
