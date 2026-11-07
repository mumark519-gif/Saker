from __future__ import annotations

import re
from typing import Any

from app.intelligence.contracts import TaskAnalysis, TaskDomain
from app.services.booking_work import is_hotel_booking_goal
from app.services.map_context import map_intent
from app.services.news_context import news_intent

SKILLS_BY_DOMAIN = {
    TaskDomain.RESEARCH: ("deep-research",),
    TaskDomain.CODING: ("coding-agent",),
    TaskDomain.DATA: ("data-analysis",),
    TaskDomain.DOCUMENT: ("document-writer", "slide-maker"),
    TaskDomain.CREATIVE: ("document-writer", "slide-maker", "image-director"),
    TaskDomain.WORK: ("browser-operator", "automation-builder", "travel-planner"),
    TaskDomain.FINANCE: ("finance-analyst", "data-analysis", "deep-research"),
}

AGENT_CAPABILITY_SCHEMA = {
    "research": {
        "purpose": "Multi-source investigation with citations",
        "domains": {TaskDomain.RESEARCH, TaskDomain.GENERAL},
        "signals": ("research", "compare", "investigate", "literature", "sources"),
        "tools": ("web_search", "research", "document_search"),
    },
    "finance": {
        "purpose": "Market and company financial analysis",
        "domains": {TaskDomain.FINANCE},
        "signals": ("valuation", "earnings", "portfolio", "stock", "dcf"),
        "tools": ("finance", "python", "web_search"),
    },
    "coding": {
        "purpose": "Repository inspection, repair, and verified coding Work",
        "domains": {TaskDomain.CODING},
        "signals": ("repository", "bug", "pytest", "pull request", "code"),
        "tools": ("files", "terminal", "git", "github"),
    },
    "documents": {
        "purpose": "Reports, memos, presentations, and document synthesis",
        "domains": {TaskDomain.DOCUMENT, TaskDomain.CREATIVE},
        "signals": ("report", "presentation", "slides", "memo", "document"),
        "tools": ("document_search",),
    },
    "data": {
        "purpose": "Quantitative analysis over datasets and calculations",
        "domains": {TaskDomain.DATA},
        "signals": ("dataset", "spreadsheet", "statistics", "analyze"),
        "tools": ("python", "document_search"),
    },
    "travel": {
        "purpose": "Travel planning and authorized booking workflows",
        "domains": {TaskDomain.WORK},
        "signals": ("hotel", "flight", "booking", "itinerary", "reservation"),
        "tools": ("booking.search", "maps", "web_search"),
    },
    "work": {
        "purpose": "Browser and operational Work with approvals",
        "domains": {TaskDomain.WORK},
        "signals": ("browser", "submit", "form", "operator"),
        "tools": ("browser", "web_search"),
    },
    "general": {
        "purpose": "Default grounded reasoning",
        "domains": {TaskDomain.GENERAL},
        "signals": (),
        "tools": (),
    },
}


def _tokenize(*parts: str) -> set[str]:
    text = " ".join(str(part or "") for part in parts).casefold()
    return {token for token in re.findall(r"[a-z0-9][a-z0-9_-]{2,}", text)}


def _score_text(haystack: set[str], needles: set[str]) -> int:
    return len(haystack & needles)


def select_capabilities(
    goal: str,
    analysis: TaskAnalysis,
    *,
    enabled_skills: list[dict[str, Any]],
    connected_connectors: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return a bounded, server-validated routing decision.

    Discovery metadata can narrow a plan but never grants tool permission. Only
    enabled skill versions and provider-verified connector installations are
    eligible, preventing a model from inventing or authorizing capabilities.
    Selection uses domain, structured capability schemas, and description
    overlap — not keyword matching alone.
    """
    goal_tokens = _tokenize(goal)
    available_skills = {str(item.get("id")): item for item in enabled_skills if item.get("id")}
    desired_skills = list(SKILLS_BY_DOMAIN.get(analysis.domain, ()))
    # Schema-aware skill ranking: prefer skills whose description/category overlap the goal.
    ranked_skills: list[tuple[int, str]] = []
    for skill_id, skill in available_skills.items():
        skill_tokens = _tokenize(
            skill_id,
            skill.get("name"),
            skill.get("description"),
            skill.get("category"),
            " ".join(str(item) for item in (skill.get("tools") or [])),
        )
        score = _score_text(goal_tokens, skill_tokens)
        if skill_id in desired_skills:
            score += 5
        if analysis.domain.value and analysis.domain.value in skill_tokens:
            score += 2
        if score > 0:
            ranked_skills.append((score, skill_id))
    ranked_skills.sort(reverse=True)
    selected_skills = [skill_id for _, skill_id in ranked_skills[:4]]
    for skill_id in desired_skills:
        if skill_id in available_skills and skill_id not in selected_skills:
            selected_skills.append(skill_id)

    selected_connectors: list[str] = []
    for connector in connected_connectors:
        connector_id = str(connector.get("id") or "")
        if not connector_id:
            continue
        status = str(connector.get("implementation_status") or connector.get("status") or "")
        # Never select catalog-only connectors as executable; still surface readiness separately.
        searchable = _tokenize(
            connector_id,
            connector.get("name"),
            connector.get("description"),
            connector.get("category"),
            status,
        )
        score = _score_text(goal_tokens, searchable)
        if analysis.requires_repository and connector_id == "github":
            score += 10
        if is_hotel_booking_goal(goal) and connector_id in {"booking", "booking-mock"}:
            score += 10
        if score >= 2:
            selected_connectors.append(connector_id)
    if analysis.requires_repository and "github" in {str(item.get("id")) for item in connected_connectors}:
        selected_connectors.append("github")

    required_tools = list(analysis.suggested_tools)
    map_request = map_intent(goal)
    news_request = news_intent(goal)
    if map_request:
        required_tools.append("maps")
    if news_request:
        required_tools.append("news")
    if is_hotel_booking_goal(goal):
        required_tools.append("booking.search")

    selected_agents: list[str] = []
    for agent_id, schema in AGENT_CAPABILITY_SCHEMA.items():
        score = 0
        if analysis.domain in schema["domains"]:
            score += 4
        score += _score_text(goal_tokens, _tokenize(*schema["signals"], schema["purpose"]))
        score += len(set(required_tools) & set(schema["tools"]))
        if agent_id in analysis.suggested_agents:
            score += 3
        if score >= 4 and agent_id != "general":
            selected_agents.append(agent_id)
    if not selected_agents:
        selected_agents = list(analysis.suggested_agents) or ["general"]

    # Executable connectors only when installation claims a live/test path.
    executable_connectors = []
    for connector in connected_connectors:
        connector_id = str(connector.get("id") or "")
        if connector_id not in selected_connectors:
            continue
        impl = str(connector.get("implementation_status") or "")
        if impl in {"live_pat", "live", "test_adapter"} or connector.get("connected") is True:
            executable_connectors.append(connector_id)

    return {
        "task_category": analysis.domain.value,
        "required_tools": list(dict.fromkeys(required_tools)),
        "selected_skills": list(dict.fromkeys(selected_skills)),
        "selected_connectors": list(dict.fromkeys(selected_connectors)),
        "executable_connectors": list(dict.fromkeys(executable_connectors)),
        "selected_agents": list(dict.fromkeys(selected_agents)),
        "needs_current_research": analysis.requires_current_data or "web_search" in analysis.suggested_tools or bool(map_request) or bool(news_request),
        "requires_approval": analysis.requires_external_action or is_hotel_booking_goal(goal),
        "requires_verification": analysis.requires_verification,
        "booking_provider_required": is_hotel_booking_goal(goal),
    }
