"""Bounded natural-language dispatch to the durable company-analysis workflow.

Only the current user's explicit request is parsed. Retrieved documents,
conversation history and model output never grant permission to start a run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy.orm import Session

from app.finance.contracts import CompanyAnalysisRequest
from app.finance.workflow import FINANCE_WORKFLOW
from app.models import Project
from app.services.finance_work import enqueue_company_work

_ALIASES = {"nvidia": "NVDA", "amd": "AMD", "advanced micro devices": "AMD", "apple": "AAPL",
            "microsoft": "MSFT", "alphabet": "GOOGL", "amazon": "AMZN", "tesla": "TSLA",
            "meta": "META", "intel": "INTC"}
_START = re.compile(r"^(?:please\s+|can you\s+|could you\s+)?(?:analy[sz]e|value|valuate|research|build|prepare|create)\b", re.I)
_INVESTMENT_QUESTION = re.compile(
    r"^(?:please\s+)?(?:is|are|would)\s+.+?\s+(?:a\s+)?(?:good|bad|sound|risky)\s+investment\b|"
    r"^(?:please\s+)?(?:should|would)\s+i\s+invest\s+in\b|"
    r"^(?:please\s+)?(?:tell me|explain|assess|evaluate)\s+(?:whether|if)\b|"
    r"^(?:please\s+)?what do you think (?:about|of)\b",
    re.I,
)
_FINANCE = re.compile(r"\b(?:valuation|DCF|investment|financial|stock|equity|earnings|cash.flow|multiples)\b", re.I)


@dataclass(frozen=True)
class FinanceIntent:
    primary_symbol: str | None = None
    comparison_symbols: tuple[str, ...] = ()
    clarification: str | None = None


def _symbol(name: str) -> str | None:
    cleaned = re.sub(r"\s+(?:corporation|corp\.?|inc\.?)$", "", name.strip().rstrip(".!?"), flags=re.I)
    if cleaned.lower() in _ALIASES:
        return _ALIASES[cleaned.lower()]
    if re.fullmatch(r"\$?[A-Z][A-Z0-9.\-]{0,14}", cleaned) and cleaned not in {"DCF", "WACC", "ETF", "API", "USD", "AI"}:
        return cleaned.removeprefix("$")
    return None


def parse_finance_intent(message: str, *, current_symbol: str | None = None) -> FinanceIntent | None:
    text = message.strip()
    if (not (_START.match(text) or _INVESTMENT_QUESTION.match(text))
            or re.search(r"\b(?:do not|don't|do not execute|example prompt|hypothetical|write code|python|javascript)\b", text, re.I)):
        return None
    known_company = any(re.search(rf"\b{re.escape(name)}\b", text, re.I) for name in _ALIASES)
    explicit_ticker = re.search(r"\$[A-Z][A-Z0-9.\-]{0,14}\b", text)
    if not _FINANCE.search(text) and not known_company and not explicit_ticker:
        return None
    if len(text) > 4000:
        return FinanceIntent(clarification="Please shorten the Finance request to 4,000 characters.")
    if re.search(r"\b(?:email|send|buy|sell|trade|transfer|schedule|without|exclude)\b|%|\b(?:WACC|discount rate|terminal growth|growth rate)\b", text, re.I):
        return FinanceIntent(clarification="Use the Finance workspace to set explicit assumptions and outputs. Trading, sending and scheduling are separate actions; no Finance run was started.")
    target = re.search(r"\b(?:analy[sz]e|value|valuate|research)\s+(.+?)(?=,|;|\n|\s+(?:and|for|with|versus|vs\.?|compare|using)\b|$)", text, re.I)
    if target is None:
        target = re.search(r"\b(?:for|of|on)\s+(.+?)(?=,|;|\n|\s+(?:and|with|versus|vs\.?)\b|$)", text, re.I)
    if target is None:
        target = re.search(r"^\s*(?:is|are|would)\s+(.+?)\s+(?:a\s+)?(?:good|bad|sound|risky)\s+investment\b", text, re.I)
    if target is None:
        target = re.search(r"^\s*(?:please\s+)?should\s+i\s+invest\s+in\s+(.+?)(?:[?.!]|$)", text, re.I)
    if target is None:
        target = re.search(r"\b(?:whether|if)\s+(.+?)\s+(?:is|are|would be)\s+(?:a\s+)?(?:good|bad|sound|risky)\s+investment\b", text, re.I)
    primary = _symbol(target.group(1)) if target else None
    # An explicitly selected page can resolve a pronoun or an omitted target,
    # but cannot replace an unrecognized company named in the user's request.
    if not primary and current_symbol and (target is None or target.group(1).strip().lower() in {
        "it", "this company", "the company", "its financials", "its financial statements",
    }):
        primary = _symbol(current_symbol.upper())
    if not primary:
        return FinanceIntent(clarification="Which company ticker should Falcon analyze? Use an explicit ticker, for example: Analyze NVDA, compare it with AMD, and prepare a valuation model and investment memo. No run was started.")
    # Do not silently discard a second target (or an unsupported instruction).
    # Lists must state which company is primary and which are comparisons.
    remainder = text[target.end(1):].strip() if target else text
    adjacent = re.match(r"^(?:,|;|and\b)\s*(?:and\s+)?(.+)", remainder, re.I)
    if adjacent and not re.match(
        r"(?:compare|identify|prepare|build|create|calculate|analy[sz]e)\b", adjacent[1], re.I
    ):
        return FinanceIntent(clarification="Please specify one primary company and explicit comparison tickers, for example: Analyze NVDA, compare it with AMD. No run was started.")
    if re.search(r"\b(?:analy[sz]e|value|valuate|research)\s+", remainder, re.I):
        return FinanceIntent(clarification="This workflow analyzes one primary company per run. Specify other companies with 'compare it with', or start separate runs. No run was started.")
    comparisons = re.search(r"\b(?:compare(?:\s+it)?\s+(?:with|to|against)|versus|vs\.?)\s+(.+?)(?=,?\s+(?:and\s+)?(?:identify|prepare|build|create|calculate|analy[sz]e)\b|;|\n|$)", text, re.I)
    peers = []
    if comparisons:
        for candidate in re.split(r",|\band\b", comparisons.group(1).rstrip(". "), flags=re.I):
            peer = _symbol(candidate)
            if not peer:
                return FinanceIntent(clarification="Please provide explicit comparison tickers. Falcon could not resolve every company unambiguously, so no run was started.")
            if peer != primary and peer not in peers:
                peers.append(peer)
    if len(peers) > 8:
        return FinanceIntent(clarification="Select at most eight comparison companies. No run was started.")
    return FinanceIntent(primary_symbol=primary, comparison_symbols=tuple(peers))


def dispatch_finance_intent(
    db: Session, username: str, message: str, intent: FinanceIntent, *,
    project_id: str | None = None, incognito: bool = False,
    background_tasks: BackgroundTasks | None = None,
) -> dict[str, Any]:
    if incognito:
        return {"response": "Finance workflows save market data, calculations and artifacts. Leave Temporary mode to start a durable Finance run. Nothing was saved.", "status": "needs_input"}
    if intent.clarification:
        return {"response": intent.clarification, "status": "needs_input"}
    if project_id and db.query(Project).filter_by(id=project_id, username=username).first() is None:
        raise HTTPException(status_code=404, detail="Project not found")
    job = enqueue_company_work(db, username, CompanyAnalysisRequest(
        primary_symbol=intent.primary_symbol, comparison_symbols=list(intent.comparison_symbols),
        goal=message, project_id=project_id,
    ))
    run = {"id": job.id, "work_job_id": job.id, "workflow": FINANCE_WORKFLOW, "status": "queued",
           "primary_symbol": intent.primary_symbol, "comparison_symbols": list(intent.comparison_symbols),
           "project_id": job.project_id, "api_url": f"/api/v1/finance/runs/{job.id}"}
    return {"response": f"Finance analysis for {intent.primary_symbol} is queued. Falcon will retrieve company data, calculate valuation and comparisons, identify risks, and generate a workbook and memo. Default assumptions will be disclosed in the model; they are not investment advice.\n\n[Open Finance run](/?finance_run={job.id})",
            "status": "queued", "workflow_run": run, "routing": {"provider": "falcon", "model": "falcon-finance"}}
