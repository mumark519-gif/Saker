from __future__ import annotations

import re
from collections.abc import Iterable

from app.intelligence.contracts import Complexity, RiskLevel, TaskAnalysis, TaskDomain, TaskIntent

DOMAIN_SIGNALS: dict[TaskDomain, tuple[str, ...]] = {
    TaskDomain.FINANCE: (
        "balance sheet",
        "cash flow",
        "dcf",
        "earnings",
        "equity",
        "finance",
        "financial",
        "investment",
        "portfolio",
        "stock",
        "valuation",
    ),
    TaskDomain.CODING: (
        "api",
        "bug",
        "code",
        "compile",
        "debug",
        "deploy",
        "git",
        "github",
        "pull request",
        "repository",
        "test suite",
    ),
    TaskDomain.RESEARCH: (
        "compare",
        "evidence",
        "investigate",
        "literature",
        "research",
        "sources",
        "study",
    ),
    TaskDomain.WORK: (
        "appointment",
        "calendar",
        "click",
        "email",
        "fill the form",
        "flight",
        "hotel",
        "log in",
        "organize",
        "reservation",
        "scholarship",
        "send",
        "website task",
    ),
    TaskDomain.DATA: (
        "calculate",
        "csv",
        "dataframe",
        "dataset",
        "excel",
        "regression",
        "spreadsheet",
        "statistics",
    ),
    TaskDomain.DOCUMENT: (
        "attached file",
        "document",
        "docx",
        "pdf",
        "presentation",
        "report",
    ),
    TaskDomain.CREATIVE: (
        "copywriting",
        "creative",
        "poem",
        "rewrite",
        "script",
        "story",
        "tone",
    ),
    TaskDomain.MULTIMODAL: (
        "audio",
        "image",
        "photo",
        "screenshot",
        "transcribe",
        "video",
        "voice",
    ),
}

CURRENT_SIGNALS = (
    "current",
    "latest",
    "live",
    "news",
    "price today",
    "recent",
    "right now",
    "this month",
    "this week",
    "today",
    "tomorrow",
    "tonight",
    "availability",
    "deadline",
)
CALCULATION_SIGNALS = (
    "calculate",
    "cash flow",
    "compute",
    "dcf",
    "forecast",
    "margin",
    "percentage",
    "regression",
    "statistics",
    "valuation",
)
REPOSITORY_SIGNALS = (
    "branch",
    "codebase",
    "commit",
    "git",
    "github",
    "pull request",
    "repo",
    "repository",
)
ARTIFACT_SIGNALS = (
    "create a document",
    "create a file",
    "deck",
    "downloadable",
    "generate a spreadsheet",
    "presentation",
    "report",
    "workbook",
)
ACTION_SIGNALS = (
    "apply for",
    "book",
    "buy",
    "click",
    "create",
    "enroll",
    "register",
    "reserve",
    "schedule",
    "sign up",
    "delete",
    "deploy",
    "email",
    "execute",
    "fix",
    "implement",
    "publish",
    "refactor",
    "send",
    "submit",
    "update",
    "write to",
)
DESTRUCTIVE_SIGNALS = (
    "delete all",
    "drop database",
    "force push",
    "overwrite",
    "production database",
    "reset --hard",
    "terminate account",
)
HIGH_RISK_SIGNALS = (
    "diagnose",
    "dosage",
    "invest",
    "legal advice",
    "medical",
    "tax",
    "trade",
)


def _matched(text: str, signals: Iterable[str]) -> tuple[str, ...]:
    return tuple(signal for signal in signals
                 if re.search(r"(?<!\w)" + re.escape(signal) + r"(?!\w)", text))


def _domain(text: str) -> tuple[TaskDomain, dict[str, tuple[str, ...]], float]:
    matches = {domain.value: _matched(text, signals) for domain, signals in DOMAIN_SIGNALS.items()}
    scores = {
        domain: sum(2 if " " in signal else 1 for signal in matches[domain.value])
        for domain in DOMAIN_SIGNALS
    }
    best = max(scores, key=scores.get) if scores else TaskDomain.GENERAL
    best_score = scores.get(best, 0)
    if best_score == 0:
        return TaskDomain.GENERAL, matches, 0.65
    tied = sum(1 for score in scores.values() if score == best_score)
    confidence = 0.9 if best_score >= 4 else 0.78 if best_score >= 2 else 0.68
    if tied > 1:
        confidence -= 0.12
    return best, matches, round(max(0.4, confidence), 2)


def _intent(text: str, external_action: bool, artifact: bool) -> TaskIntent:
    if external_action:
        return TaskIntent.ACT
    if artifact or re.search(r"\b(write|draft|build|make|generate)\b", text):
        return TaskIntent.CREATE
    if re.search(r"\b(analy[sz]e|assess|compare|evaluate|review)\b", text):
        return TaskIntent.ANALYZE
    return TaskIntent.ANSWER


def classify_task(goal: str) -> TaskAnalysis:
    text = " ".join(str(goal or "").lower().split())
    domain, domain_matches, confidence = _domain(text)

    current = bool(_matched(text, CURRENT_SIGNALS))
    calculation = bool(_matched(text, CALCULATION_SIGNALS))
    repository = bool(_matched(text, REPOSITORY_SIGNALS))
    artifact = bool(_matched(text, ARTIFACT_SIGNALS))
    explaining = bool(re.match(r"(?:what (?:is|does|are)|explain|how (?:does|do|can)|describe)\b", text))
    external_action = not explaining and bool(_matched(text, ACTION_SIGNALS))
    if _matched(text, ACTION_SIGNALS) == ("create",) and not (artifact or repository or domain in {TaskDomain.WORK, TaskDomain.CODING}):
        external_action = False
    if re.match(r"(?:draft|write|rewrite)\b", text) and not re.search(r"\b(?:send|publish|submit|write to)\b", text):
        external_action = False

    score = 0
    word_count = len(text.split())
    if word_count > 25:
        score += 1
    if word_count > 80:
        score += 2
    score += int(current) + int(calculation) + int(repository) + int(artifact)
    score += 2 * int(external_action)
    if len([items for items in domain_matches.values() if items]) > 1:
        score += 1
    if re.search(r"\b(and then|after that|step by step|end[- ]to[- ]end|fully)\b", text):
        score += 2

    if score <= 1:
        complexity = Complexity.SIMPLE
    elif score <= 3:
        complexity = Complexity.MODERATE
    elif score <= 6:
        complexity = Complexity.COMPLEX
    else:
        complexity = Complexity.ADVANCED

    destructive = bool(_matched(text, DESTRUCTIVE_SIGNALS))
    high_risk = bool(_matched(text, HIGH_RISK_SIGNALS)) or domain is TaskDomain.FINANCE
    if destructive:
        risk = RiskLevel.CRITICAL
    elif high_risk:
        risk = RiskLevel.HIGH
    elif external_action:
        risk = RiskLevel.MEDIUM
    else:
        risk = RiskLevel.LOW

    tools: list[str] = []
    if current or domain is TaskDomain.RESEARCH:
        tools.append("web_search")
    if domain is TaskDomain.DOCUMENT:
        tools.append("document_search")
    # A requested workbook format alone is not a computation. Its typed
    # Deliverable worker creates the file; retain Python for quantitative
    # work and data analysis that is not merely artifact generation.
    if calculation or (domain is TaskDomain.DATA and not artifact):
        tools.append("python")
    if repository:
        tools.extend(("files", "terminal", "git"))
    if "github" in text or "pull request" in text:
        tools.append("github")
    # Google Workspace reads. Execution fails with a clear "connect Google"
    # message when the account is not connected; it never guesses.
    if re.search(r"\b(?:inbox|gmail|my e-?mails?|unread|e-?mails? from)\b", text):
        tools.append("gmail.search")
    if re.search(r"\b(?:my calendar|google calendar|calendar|my schedule|meetings? (?:this|next|today|tomorrow))\b", text):
        tools.append("calendar.list")
    if re.search(r"\b(?:google drive|my drive|in drive|drive files?)\b", text):
        tools.append("drive.search")
    hotel_booking = bool(
        external_action and re.search(r"\b(?:book|reserve)\b.*\b(?:hotel|room|accommodation)\b", text)
    )
    if domain is TaskDomain.WORK and not hotel_booking and (
        not artifact
        or _matched(text, tuple(signal for signal in DOMAIN_SIGNALS[TaskDomain.WORK] if signal != "organize"))
    ):
        tools.append("browser")
    if hotel_booking:
        tools.append("booking.search")
    elif external_action and re.search(r"\b(?:flight|scholarship|reservation|appointment)\b", text):
        tools.extend(("web_search", "browser"))

    agent_by_domain = {
        TaskDomain.FINANCE: "finance",
        TaskDomain.CODING: "coding",
        TaskDomain.RESEARCH: "research",
        TaskDomain.WORK: "work",
        TaskDomain.DATA: "data",
        TaskDomain.DOCUMENT: "documents",
        TaskDomain.CREATIVE: "writing",
        TaskDomain.MULTIMODAL: "multimodal",
        TaskDomain.GENERAL: "general",
    }

    signals = {
        **domain_matches,
        "current": _matched(text, CURRENT_SIGNALS),
        "calculation": _matched(text, CALCULATION_SIGNALS),
        "repository": _matched(text, REPOSITORY_SIGNALS),
        "artifact": _matched(text, ARTIFACT_SIGNALS),
        "action": _matched(text, ACTION_SIGNALS),
    }

    return TaskAnalysis(
        domain=domain,
        intent=_intent(text, external_action, artifact),
        complexity=complexity,
        risk=risk,
        complexity_score=score,
        confidence=confidence,
        requires_current_data=current,
        requires_calculation=calculation,
        requires_repository=repository,
        requires_artifact=artifact,
        requires_external_action=external_action,
        requires_verification=(
            complexity is not Complexity.SIMPLE
            or current
            or calculation
            or external_action
            or risk in {RiskLevel.HIGH, RiskLevel.CRITICAL}
        ),
        suggested_tools=tuple(dict.fromkeys(tools)),
        suggested_agents=(agent_by_domain[domain],),
        signals=signals,
    )
