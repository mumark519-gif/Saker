from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.models import PlanTier

# Backend source of truth. UI must not invent prices or feature claims.
PLAN_CATALOG: dict[str, dict[str, Any]] = {
    # Saker is a paid product. New accounts start on a short trial that ends on its own.
    "free": {
        "code": "free",
        "work_tasks": 5,
        "name": "Trial",
        "audience": "individual",
        "tagline": "Try everything for 7 days, then pick a plan",
        "price_month_cents": 0,
        "price_year_cents": 0,
        "monthly_credits": 15_000,
        "trial_days": 7,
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
            "7 days, no card needed",
            "5 Saker tasks and a small credit allowance for Saker Code",
            "Every core feature, so you can judge it properly",
            "Pick a plan any time; the trial ends on its own",
        ],
        "recommended": False,
    },
    "key": {
        "code": "key",
        "work_tasks": 0,
        "name": "Key",
        "audience": "individual",
        "tagline": "Bring your own API key and pay only for the machine",
        "price_month_cents": 900,
        "price_year_cents": 9000,
        "monthly_credits": 10_000,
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
        "highlights": [
            "Saker Code with your own Anthropic, OpenAI, Google or xAI key",
            "Any model your key can use, at your provider's price",
            "Up to 3 background coding agents at once",
            "Import from GitHub and open pull requests",
            "MCP tool servers, skills, rules and extensions",
            "Saker Work to explore (verified tasks come with Pro)",
        ],
        "recommended": False,
    },
    "pro": {
        "code": "pro",
        "work_tasks": 60,
        "name": "Pro",
        "audience": "individual",
        "tagline": "For people who hand Saker real work every week",
        "price_month_cents": 2000,
        "price_year_cents": 20000,
        "monthly_credits": 60_000,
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
            "Bring your own API key: those requests use no credits",
        ],
        "recommended": True,
    },
    "max": {
        "code": "max",
        "work_tasks": 250,
        "name": "Max",
        "audience": "individual",
        "tagline": "For heavy daily use across both products",
        "price_month_cents": 10000,
        "price_year_cents": 100000,
        "monthly_credits": 350_000,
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
            "Over four times the Pro tasks and nearly six times the credits",
            "Up to 8 coding agents at once",
            "Every frontier model, including Claude Opus and GPT-6.2",
            "Longer agent runs and priority queue",
            "All extensions, skills and MCP servers",
            "Bring your own API key: those requests use no credits",
        ],
        "recommended": False,
    },
    "ultra": {
        "code": "ultra",
        "work_tasks": 500,
        "name": "Ultra",
        "audience": "individual",
        "tagline": "For power users running many agents at once",
        "price_month_cents": 20000,
        "price_year_cents": 200000,
        "monthly_credits": 700_000,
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
            "Bring your own API key: those requests use no credits",
        ],
        "recommended": False,
    },
    "team": {
        "code": "team",
        "work_tasks": 100,
        "name": "Team",
        "audience": "business",
        "tagline": "Shared workspaces for teams",
        "price_month_cents": 4000,
        "price_year_cents": 40000,
        "monthly_credits": 120_000,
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
            "Bring your own API key: those requests use no credits",
        ],
        "recommended": False,
        "per_seat": True,
    },
    "enterprise": {
        "code": "enterprise",
        "work_tasks": None,
        "name": "Enterprise",
        "audience": "business",
        "tagline": "From $60 a seat, billed yearly, with custom limits",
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
            "Require your company's own model keys for every request",
            "User provisioning, audit logs and invoice billing",
            "Control which repositories, models and MCP servers are allowed",
            "Custom data retention and network policies",
            "Dedicated support and an SLA",
            "Bring your own API key: those requests use no credits",
        ],
        "recommended": False,
        "contact_sales": True,
    },
}

FEATURE_MATRIX: list[dict[str, Any]] = [
    {"group": "How you pay", "feature": "Saker Work: only tasks that finish with proof count", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "How you pay", "feature": "Saker Code: credits used only after the work happens", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "How you pay", "feature": "Errors from the model provider are never charged", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "How you pay", "feature": "Your own API keys use no credits", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Usage", "feature": "Saker Work verified tasks a month", "free": "Explore", "key": "Explore", "pro": "60", "max": "250", "team": "100 / seat", "enterprise": "Custom"},
    {"group": "Usage", "feature": "Saker Code credits a month", "free": "10k ($1)", "key": "10k ($1)", "pro": "60k ($6)", "max": "350k ($35)", "team": "120k ($12) / seat", "enterprise": "Custom / pooled"},
    {"group": "Usage", "feature": "Price (monthly)", "free": "$0", "key": "$9", "pro": "$20", "max": "$100", "team": "$40 / seat", "enterprise": "From $60 / seat"},
    {"group": "Usage", "feature": "Concurrent cloud agents", "free": "1", "key": "3", "pro": "3", "max": "8", "team": "5 / seat pool", "enterprise": "Custom"},
    {"group": "Saker Work", "feature": "Work and Cowork modes", "free": "—", "key": "—", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Work", "feature": "Proof receipts you can share", "free": "—", "key": "—", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Work", "feature": "Gmail, Calendar and Drive with approvals", "free": "Connect", "key": "Connect", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Work", "feature": "Routines on a schedule", "free": "—", "key": "—", "pro": "Yes", "max": "Yes", "team": "Shared", "enterprise": "Shared"},
    {"group": "Saker Code", "feature": "Coding agent", "free": "Limited", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Agents that run after you close the tab", "free": "—", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Pause, resume and cancel agents", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Checkpoints and approvals", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Inline edits and multi-file changes", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Agent in the editor", "free": "Limited", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Ask / Plan / Agent / Debug modes", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Models", "feature": "Frontier models", "free": "Limited", "key": "Your key", "pro": "Yes*", "max": "Yes*", "team": "Yes*", "enterprise": "Yes*"},
    {"group": "Models", "feature": "Model-aware credit rates", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Customize", "feature": "Project rules", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Customize", "feature": "Skills", "free": "Personal", "key": "Personal+project", "pro": "Personal+project", "max": "Full", "team": "Team skills", "enterprise": "Org-managed"},
    {"group": "Customize", "feature": "Marketplace plugins", "free": "Browse", "key": "Install", "pro": "Install", "max": "Install", "team": "Team marketplace", "enterprise": "Allowlists"},
    {"group": "Customize", "feature": "MCP connectors", "free": "—", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Policy-controlled", "enterprise": "Policy-controlled"},
    {"group": "GitHub", "feature": "Import and pull requests", "free": "—", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Saker Code", "feature": "Desktop IDE for Windows, macOS and Linux", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
    {"group": "Business", "feature": "Centralized billing & admin", "free": "—", "key": "—", "pro": "—", "max": "—", "team": "Yes", "enterprise": "Yes"},
    {"group": "Business", "feature": "SSO (SAML/OIDC)", "free": "—", "key": "—", "pro": "—", "max": "—", "team": "Ready", "enterprise": "Yes"},
    {"group": "Business", "feature": "SCIM / audit logs / invoice", "free": "—", "key": "—", "pro": "—", "max": "—", "team": "—", "enterprise": "Yes"},
    {"group": "Security", "feature": "Tests run in isolated sandboxes", "free": "Yes", "key": "Yes", "pro": "Yes", "max": "Yes", "team": "Yes", "enterprise": "Yes"},
]

PRICING_FAQ: list[dict[str, str]] = [
    {
        "q": "When am I charged?",
        "a": "Only for work that actually happened. In Saker Work, a task counts toward your plan only when it finishes with proof; tasks that fail, are cancelled or don't pass verification are free. In Saker Code, credits come off after a model answers, never in advance, and errors from the model provider cost nothing.",
    },
    {
        "q": "Can I use my own API key?",
        "a": "Yes, on every plan, including Free. Add your Anthropic, OpenAI, Google or xAI key in Settings. Requests that run on your key use no Saker credits; you pay the provider directly at their price. Plan limits like how many agents run at once still apply.",
    },
    {
        "q": "Does one plan cover both products?",
        "a": "Yes. Every plan includes Saker Work and Saker Code. You get a monthly number of verified tasks in Saker Work and monthly credits in Saker Code, on one bill.",
    },
    {
        "q": "What is the right plan for me?",
        "a": "Start on Free to try it. Key is for developers who already have an API key and want Saker Code's agents and IDE for $9. Pro suits people who hand Saker real work every week, Max is for heavy daily use, Team is for shared workspaces, and Enterprise adds single sign-on, invoices and custom limits.",
    },
    {
        "q": "What counts as a verified task?",
        "a": "In Saker Work, a task counts only when it finishes with evidence for every step and passes an independent check. Tasks that fail verification, fail or are cancelled are free. A task counts as one if it used up to $0.15 of model use; a bigger task counts as up to five, by what it actually used.",
    },
    {
        "q": "How do Individual and Business plans differ?",
        "a": "Individual plans are for one person. Business plans add seats, admin controls, shared projects and security controls.",
    },
    {
        "q": "How do Saker Code credits work?",
        "a": "Credits match what the model really costs: 10,000 credits are $1 of model use at the provider's list price. After a model answers, Saker takes exactly that answer's cost, never more and never in advance. Cheaper models stretch your credits much further. Requests on your own API key don't use credits.",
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
        "q": "What do I get on the Key plan?",
        "a": "Everything in Saker Code with your own model key: background agents (3 at once), GitHub, MCP tool servers, skills and the IDE. Your provider bills you for the model; your $9 covers Saker's machines. Saker Work's verified tasks need Pro or above, because Work runs on Saker's models.",
    },
    {
        "q": "Is there a yearly discount?",
        "a": "Yes. Pay yearly and get two months free.",
    },
    {
        "q": "Do you offer a free trial?",
        "a": "Yes. Every new account gets 7 days with 5 Saker tasks and some Saker Code credits, no card needed. After that, pick a plan to keep going.",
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
        "a": "Yes. The Saker Code IDE is a desktop app for Windows, macOS and Linux; download it from the Download page. Chat, background agents and Saker Work run in your browser.",
    },
]

# The two pricing ideas Saker leads with. Each one must stay true in code:
# Work counting lives in work/app/services/work_usage.py, Code credits in services/credits.py.
PRICING_PROMISES: list[dict[str, str]] = [
    {
        "id": "finished-work",
        "title": "Pay only for work that happened",
        "text": "A Saker Work task counts only when it finishes with proof. Saker Code takes credits after a model answers, never before. Failed, cancelled and unverified work is free, and so are provider errors.",
    },
    {
        "id": "own-key",
        "title": "Your own key, zero credits",
        "text": "In Saker Code, add your Anthropic, OpenAI, Google or xAI key on any plan, including Free. Those requests use no Saker credits. You pay the provider directly, at their price. The $9 Key plan is built for this.",
    },
]

# 1 credit = $0.0001 of the model's list price, so 10,000 credits = $1 of model use.
# Credits per 1k tokens = 10 x the provider's $ per 1M tokens. Keep these at list price:
# included credits are sized so no plan loses money even when fully used.
CREDITS_PER_DOLLAR = 10_000
MODEL_CREDIT_RATES: dict[str, dict[str, int]] = {
    # Unknown models are billed like a frontier model so a missing entry can't lose money.
    "default": {"in_per_1k": 40, "out_per_1k": 200},
    "openai:gpt-4o-mini": {"in_per_1k": 2, "out_per_1k": 6},
    "openai:gpt-4o": {"in_per_1k": 25, "out_per_1k": 100},
    "openai:gpt-6.2-astra": {"in_per_1k": 80, "out_per_1k": 400},
    "openai:gpt-6.2-sol": {"in_per_1k": 20, "out_per_1k": 100},
    "anthropic:claude-opus-5-5": {"in_per_1k": 40, "out_per_1k": 200},
    "anthropic:claude-sonnet-5-5": {"in_per_1k": 20, "out_per_1k": 100},
    "anthropic:claude-haiku-5-5": {"in_per_1k": 1, "out_per_1k": 5},
    "anthropic:claude-fable-5-2": {"in_per_1k": 80, "out_per_1k": 400},
    "anthropic:claude-sonnet-4-5-20250929": {"in_per_1k": 30, "out_per_1k": 150},
    "google:gemini-4-carbon": {"in_per_1k": 40, "out_per_1k": 200},
    "google:gemini-4-argon": {"in_per_1k": 40, "out_per_1k": 200},
    "google:gemini-4-neon": {"in_per_1k": 20, "out_per_1k": 100},
    "google:gemini-4-hydrogen": {"in_per_1k": 10, "out_per_1k": 50},
    "google:gemini-2.5-pro": {"in_per_1k": 13, "out_per_1k": 100},
    "xai:grok-4.7": {"in_per_1k": 20, "out_per_1k": 60},
}


def list_plans(audience: str | None = None) -> list[dict[str, Any]]:
    plans = [dict(PLAN_CATALOG[k]) for k in ("free", "key", "pro", "max", "team", "enterprise")]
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
        hidden |= {"Desktop IDE for Windows, macOS and Linux", "Is there a desktop app?"}
    if not settings.sandbox_enabled:
        hidden.add("Tests run in isolated sandboxes")
    matrix = [row for row in FEATURE_MATRIX if row["feature"] not in hidden]
    faq = []
    for item in PRICING_FAQ:
        if item["q"] in hidden:
            continue
        if item["q"] == "How does Saker use my code?" and not settings.sandbox_enabled:
            item = {**item, "a": "Your code is never used to train models, and your keys are encrypted and never sent to the browser."}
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


TRIAL_DAYS = 7


def trial_ends_at(user) -> datetime | None:
    """When a trial account's trial ends; None for paid plans."""
    if user.plan != PlanTier.free:
        return None
    started = user.created_at or datetime.now(timezone.utc)
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return started + timedelta(days=TRIAL_DAYS)


def trial_active(user, now: datetime | None = None) -> bool:
    ends = trial_ends_at(user)
    return ends is not None and (now or datetime.now(timezone.utc)) < ends


def monthly_credits_for(plan: PlanTier) -> int:
    entry = PLAN_CATALOG.get(plan.value) or PLAN_CATALOG["free"]
    return int(entry.get("monthly_credits") or 10_000)


def estimate_credits(model_id: str, tokens_in: int, tokens_out: int) -> int:
    rates = MODEL_CREDIT_RATES.get(model_id) or MODEL_CREDIT_RATES["default"]
    return max(
        1,
        (tokens_in * rates["in_per_1k"] + tokens_out * rates["out_per_1k"] + 999) // 1000,
    )
