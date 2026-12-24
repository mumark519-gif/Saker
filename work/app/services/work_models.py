"""Models and effort levels offered in the Saker message bar.

The picker shows real model names with their provider. A model is usable only
when its provider is configured on this server and a cost ceiling exists for
it, so Saker never offers a model that would fail. A choice is sent as
``"<model id>:<effort>"`` (for example ``"claude-sonnet-5-6:high"``). Older
choices (``auto``, ``fast``, ``thorough``, ``provider:<name>``, ``saker*``) are
still accepted.
"""
from __future__ import annotations

import json
import os
import re

# Same lineup, names, order and words as Saker Code (code/apps/api/app/ai/registry.py, MODELS and DESCRIPTIONS);
# code/tests/test_model_parity.py checks it. Gemini shows Google's three newest models.
MODELS = [
    {"id": "auto", "label": "Auto", "provider": "auto",
     "description": "Picks the most efficient model for each task"},
    {"id": "claude-fable-5-2", "label": "Claude Fable 5.2", "provider": "anthropic",
     "description": "Most capable, for the hardest work"},
    {"id": "claude-opus-5-6", "label": "Claude Opus 5.6", "provider": "anthropic",
     "description": "For complex work"},
    {"id": "claude-sonnet-5-6", "label": "Claude Sonnet 5.6", "provider": "anthropic",
     "description": "Most efficient for everyday tasks"},
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5", "provider": "anthropic",
     "description": "Fastest, for quick tasks"},
    {"id": "gpt-6.3-astra", "label": "GPT-6.3 Astra", "provider": "openai",
     "description": "OpenAI's most capable, for complex work"},
    {"id": "gpt-6.2-sol", "label": "GPT-6.2 Sol", "provider": "openai",
     "description": "Most efficient for everyday tasks"},
    {"id": "gpt-6-luna", "label": "GPT-6 Luna", "provider": "openai",
     "description": "OpenAI's fastest and lightest, for quick tasks"},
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

# On Max and above only (the same models as Saker Code's plans.MAX_ONLY_MODELS). Other plans see them locked.
MAX_ONLY = {"claude-fable-5-2", "gpt-6.3-astra"}
TOP_MODEL_PLANS = {"max", "ultra", "enterprise"}
# Free keeps to the low-cost models (the same as Saker Code's plans.FREE_MODELS); the rest are on Pro and above.
FREE_MODELS = {"claude-sonnet-5-6", "claude-haiku-5-5", "gpt-6-luna", "gpt-6.2-sol", "gemini-4-neon", "gemini-4-hydrogen"}
FREE_PLANS = {"free", "key"}
# What Auto uses on Free, cheapest first, whatever the kind of task.
FREE_AUTO = ["gpt-6-luna", "claude-haiku-5-5", "gemini-4-hydrogen", "gpt-6.2-sol", "claude-sonnet-5-6", "gemini-4-neon"]

# ---------------------------------------------------------------- Auto, and switching providers when one fails
# Auto uses the provider set in SAKER_AUTO_PROVIDER (OpenAI unless set otherwise) when it's connected and working:
# an efficient model for everyday messages, a frontier one for high effort and Research. A provider that runs out of
# credit or fails is avoided for a while, and the same task carries on with the other one.
# Auto and stand-ins never pick a Max-only model, so they work the same on every plan.
# Grok 4.7 is xAI's only model here, so it serves both tiers. Set SAKER_AUTO_PROVIDER=xai to make it Auto's first pick.
EFFICIENT = {"openai": "gpt-6.2-sol", "anthropic": "claude-sonnet-5-6", "gemini": "gemini-4-neon", "xai": "grok-4.7"}
FRONTIER = {"openai": "gpt-6.3-astra", "anthropic": "claude-opus-5-6", "gemini": "gemini-4-carbon", "xai": "grok-4.7"}
# The order Auto tries providers in after the preferred one, and the order stand-ins come in.
PROVIDER_ORDER = ("openai", "anthropic", "gemini", "xai")
COUNTERPART = {"claude-fable-5-2": "gpt-6.3-astra", "gpt-6.3-astra": "claude-opus-5-6",
               "claude-opus-5-6": "gpt-6.2-sol", "claude-sonnet-5-6": "gpt-6.2-sol", "claude-haiku-5-5": "gpt-6.2-sol",
               "gpt-6.2-sol": "claude-sonnet-5-6", "gpt-6-luna": "claude-haiku-5-5",
               "gemini-4-carbon": "claude-opus-5-6", "gemini-4-neon": "gpt-6.2-sol", "gemini-4-hydrogen": "gpt-6.2-sol",
               "grok-4.7": "gpt-6.2-sol"}
# The same tier on each provider, so a turn can move to whichever provider is still answering.
TIER = {"claude-fable-5-2": "frontier", "gpt-6.3-astra": "frontier", "claude-opus-5-6": "frontier",
        "gemini-4-carbon": "frontier"}


def stand_ins(model: str) -> list[str]:
    """Models of the same tier on the other providers, in the order to try them."""
    table = FRONTIER if TIER.get(model) == "frontier" else EFFICIENT
    mine = BY_ID.get(model, {}).get("provider")
    first = COUNTERPART.get(model)
    rest = [table[p] for p in PROVIDER_ORDER if p != mine and table[p] != first]
    out = [m for m in dict.fromkeys([first, *rest]) if m and m != model]
    # Only a Max-only model stands in for a Max-only model, so no plan gets one by accident.
    return out if model in MAX_ONLY else [m for m in out if m not in MAX_ONLY]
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
    # SAKER_MODEL_PROVIDERS=openai,anthropic limits tasks to the providers you pay for. A key can stay set for
    # other uses (Google's key also makes videos) without its chat models being tried and failing on every task.
    allowed = {p.strip().lower() for p in (os.getenv("SAKER_MODEL_PROVIDERS") or "").split(",") if p.strip()}
    if allowed:
        keys = {p: ok and p in allowed for p, ok in keys.items()}
    first = (os.getenv("SAKER_AUTO_PROVIDER") or "openai").strip().lower()
    order = [first] + [p for p in PROVIDER_ORDER if p != first]
    ready = [p for p in order if keys.get(p)]
    return [p for p in ready if not is_down(p)] or ready


def auto_model(effort: str, *, heavy: bool = False, plan: str | None = None) -> str:
    providers = task_providers()
    provider = providers[0] if providers else "anthropic"
    if plan in FREE_PLANS:
        return next((m for m in FREE_AUTO if BY_ID[m]["provider"] in providers), EFFICIENT[provider])
    if not (heavy or effort in {"high", "max"}):
        return EFFICIENT[provider]
    # Heavy work goes to the first ready provider whose frontier model is on every plan (Opus or Gemini Carbon,
    # not Fable or Astra), so Auto works the same on Pro and Max.
    for name in providers:
        if FRONTIER[name] not in MAX_ONLY:
            return FRONTIER[name]
    return EFFICIENT[provider]

# ---------------------------------------------------------------- Auto picks a model for the kind of task
# Auto reads the person's latest message and sorts it into one kind of task, then takes the first model on that
# kind's list whose provider is connected and working and which the person's plan includes. "everyday" keeps
# the provider order above. If the picked model fails or hits a limit mid-task, the turn moves on (stand_ins).
CODE_WORDS = re.compile(
    r"```|\b(code|coding|bug|debug|script|function|python|javascript|typescript|java|sql|regex|api|repo|github|"
    r"deploy|compile|stack ?trace|traceback|refactor|unit tests?|html|css|react|backend|frontend)\b", re.I)
ANALYSIS_WORDS = re.compile(
    r"\b(analy[sz]e|analysis|compare|comparison|spreadsheet|csv|excel|dataset|data set|statistics|chart|pdf|"
    r"long document|contract|research paper)\b", re.I)
WRITING_WORDS = re.compile(
    r"\b(write|draft|rewrite|email|essay|letter|blog|article|caption|proofread|reword|tone|summari[sz]e|translate)\b",
    re.I)
AUTO_PICKS = {
    # The hardest work: Research, and high or max effort. Fable and Astra only on Max and above.
    "hardest": ["claude-fable-5-2", "gpt-6.3-astra", "claude-opus-5-6", "gemini-4-carbon", "grok-4.7"],
    "code": ["grok-4.7", "claude-sonnet-5-6", "gpt-6.2-sol", "gemini-4-neon"],
    "analysis": ["gemini-4-neon", "claude-sonnet-5-6", "gpt-6.2-sol", "grok-4.7"],
    "writing": ["claude-sonnet-5-6", "gpt-6.2-sol", "gemini-4-neon", "grok-4.7"],
    "quick": ["claude-haiku-5-5", "gemini-4-hydrogen", "gpt-6-luna", "gpt-6.2-sol", "grok-4.7"],
    # Hands-on work in a browser, an app or the person's accounts: many steps with tools and screenshots, so a model
    # that's strong and quick with tools, never the lightest one (however short the message is).
    "action": ["claude-sonnet-5-6", "gpt-6.2-sol", "gemini-4-neon", "grok-4.7"],
}
ACTION_WORDS = re.compile(
    r"https?://|\bwww\.|\b[a-z0-9-]+\.(com|pk|net|org|io|co|ai|app|dev|uk|in|ae)\b|"
    r"\b(go to|open|visit|browse|log ?in|sign ?(in|up)|fill (in|out)|book|order|buy|purchase|checkout|add to cart|"
    r"apply for|submit|upload|download|click|navigate|my (gmail|inbox|email|calendar|drive|account)|"
    r"on (the )?(site|website|page|app)|in my (browser|chrome|computer))\b", re.I)
LONG_INPUT_CHARS = 6000
QUICK_CHARS = 160


def task_kind(text: str, effort: str = "medium", *,
              research: bool = False) -> str:
    """The kind of task a message is, for Auto: hardest, code, action, analysis, writing, quick or everyday."""
    text = text or ""
    if research or effort in {"high", "max"}:
        return "hardest"
    if CODE_WORDS.search(text):
        return "code"
    if ACTION_WORDS.search(text):
        return "action"
    if len(text) > LONG_INPUT_CHARS or ANALYSIS_WORDS.search(text):
        return "analysis"
    if WRITING_WORDS.search(text):
        return "writing"
    if effort == "low" or len(text.strip()) < QUICK_CHARS:
        return "quick"
    return "everyday"


def auto_pick(text: str, effort: str, *, research: bool = False, plan: str | None = None) -> str:
    """The model Auto uses for this message: the best ready model for its kind of task that the plan includes."""
    kind = task_kind(text, effort, research=research)
    ready = task_providers()
    picks = FREE_AUTO if plan in FREE_PLANS else AUTO_PICKS.get(kind, [])
    for model in picks:
        if BY_ID[model]["provider"] in ready and not is_down(BY_ID[model]["provider"]) and plan_allows(model, plan):
            return model
    return auto_model(effort, heavy=kind == "hardest", plan=plan)


# Earlier names for the same choices.
ALIASES = {"saker-max": "claude-opus-5-6", "saker": "claude-sonnet-5-6", "saker-swift": "claude-haiku-5-5",
           "claude-opus-5-5": "claude-opus-5-6", "claude-sonnet-5-5": "claude-sonnet-5-6",
           "gpt-6.1-terra": "gpt-6.2-sol", "gpt-6.2-astra": "gpt-6.3-astra",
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

# What each effort level means to Claude (output_config.effort), and how much room it leaves for thinking, which counts
# toward max_tokens. "Max" asks for xhigh: Anthropic recommends it for the hardest work and says its own "max" level
# often costs much more for little gain.
CLAUDE_EFFORT = {"low": "low", "medium": "medium", "high": "high", "max": "xhigh"}
THINKING_ROOM = {"low": 8_000, "medium": 8_000, "high": 24_000, "max": 48_000}


def effort_of(choice: str | None) -> str:
    """The effort level in a stored choice: "claude-opus-5-6:high" -> "high"."""
    if choice == "fast":
        return "low"
    if choice == "thorough":
        return "high"
    level = str(choice or "").rpartition(":")[2]
    return level if level in EFFORTS else DEFAULT_EFFORT


def claude_effort(model: str, effort: str) -> str | None:
    """The effort to send to a Claude model; None keeps the model's own default. Fable is built to run at high, so
    the everyday setting leaves it there instead of turning it down."""
    if effort == DEFAULT_EFFORT and model.startswith("claude-fable"):
        return None
    return CLAUDE_EFFORT.get(effort)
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


def plan_allows(model: str, plan: str | None) -> bool:
    """False when the model is on Max and above and the plan is below that, or the plan is Free and the model isn't
    one of Free's low-cost models. ``plan`` None means no shared billing (local development), where nothing is locked."""
    model = ALIASES.get(model, model)
    if plan is None or model == "auto":
        return True
    if plan in FREE_PLANS and model not in FREE_MODELS:
        return False
    return model not in MAX_ONLY or plan in TOP_MODEL_PLANS


def plan_needed(model: str) -> str:
    """The plan that unlocks this model: "max" for Fable and Astra, "pro" for the rest."""
    return "max" if ALIASES.get(model, model) in MAX_ONLY else "pro"


def require_plan(choice: str | None, plan: str | None) -> None:
    """Raise PermissionError when a stored choice ("<model>:<effort>") names a model the plan doesn't include."""
    model = (choice or "").partition(":")[0]
    if model and not plan_allows(model, plan):
        name = BY_ID.get(ALIASES.get(model, model), {}).get("label", "This model")
        tier = "Max" if plan_needed(model) == "max" else "Pro"
        raise PermissionError(f"{name} is on the {tier} plan and above. Pick another model, or switch to {tier}.")


def person_plan(db, username: str) -> str | None:
    """The person's shared plan for model access, or None when Work runs without Saker Code's billing."""
    from app.enterprise.billing import shared
    from app.enterprise.billing.service import effective_plan

    if not shared.enabled():
        return None
    return effective_plan(db, username)


def list_choices(plan: str | None = None) -> dict:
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
        allowed = plan_allows(m["id"], plan)
        models.append({
            "id": m["id"], "label": m["label"], "description": m["description"],
            "provider": m["provider"], "provider_name": PROVIDER_NAMES.get(m["provider"], m["provider"]),
            # Like Claude: heavier models use your 5-hour and weekly limits faster (usage follows real model cost).
            "usage": usage_weight(m["provider"], m["id"]),
            "plan_locked": not allowed,
            "plan_needed": plan_needed(m["id"]),
            "available": configured and priced and runs and allowed,
            "reason": None if configured and priced and runs and allowed else (
                "Coming soon to Work tasks" if not runs else
                "Not connected on this server" if not configured else
                "Not set up for tasks yet" if not priced else
                "On Max and above" if plan_needed(m["id"]) == "max" else "On Pro and above"),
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
