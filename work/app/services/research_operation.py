"""Shared sourced research operation for API compatibility and Work workers."""

from __future__ import annotations

import math
from collections.abc import Callable
from copy import deepcopy
from typing import Any
from urllib.parse import urlsplit

from app.intelligence.research import ResearchController, Source


def search_queries(query: str, mode: str) -> list[str]:
    """Build a small, deterministic search set for the selected research mode."""

    query = query.strip()
    if mode == "quick":
        return [query]
    if mode == "market":
        return [query, f"{query} market size trends competitors", f"{query} industry outlook risks"]
    if mode == "academic":
        return [query, f"{query} peer reviewed study", f"{query} systematic review evidence"]
    return [query, f"{query} primary sources evidence", f"{query} limitations opposing analysis"]


def normalise_search_response(raw: Any) -> tuple[list[dict[str, Any]], str | None]:
    """Accept both legacy list responses and the canonical provider envelope."""

    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)], None
    if not isinstance(raw, dict):
        return [], "The search provider returned an unsupported response."
    if raw.get("success") is False:
        return [], "Web search is unavailable. Check the configured provider and retry."

    rows = raw.get("results", raw.get("output", []))
    if not isinstance(rows, list):
        return [], "The search provider returned malformed results."
    return [item for item in rows if isinstance(item, dict)], None


def validate_search_plan(queries: list[str]) -> list[str]:
    if not isinstance(queries, list) or not 1 <= len(queries) <= 6:
        raise ValueError("Search plan must contain one to six queries")
    if any(not isinstance(item, str) or not item.strip() or len(item.strip()) > 2000 for item in queries):
        raise ValueError("Each search query must contain one to 2000 characters")
    normalized = [item.strip() for item in queries]
    if len(set(normalized)) != len(normalized):
        raise ValueError("Search queries must be distinct")
    return normalized


def perform_research(query: str, mode: str, *, search: Callable[[str], Any] | None = None,
                     queries: list[str] | None = None) -> dict[str, Any]:
    from app.tools.web_search import web_search

    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    queries = validate_search_plan(queries) if queries is not None else search_queries(query, mode)

    for search_query in queries:
        found, error = normalise_search_response((search or web_search)(search_query))
        rows.extend(found)
        if error and error not in errors:
            errors.append(error)

    sources = []
    omitted = False
    for item in rows[:60]:
        url = item.get("url") or item.get("href")
        snippet = item.get("content") or item.get("snippet")
        title = item.get("title") or ""
        try:
            if not isinstance(url, str) or not isinstance(snippet, str) or not isinstance(title, str):
                raise ValueError("Invalid source text")
            url = url.strip()
            parsed = urlsplit(url)
            if (len(url) > 2048 or parsed.scheme not in {"http", "https"} or not parsed.hostname
                    or parsed.username or parsed.password or not snippet.strip()):
                raise ValueError("Invalid source link or missing excerpt")
            score = float(item["score"]) if item.get("score") is not None else 0.5
            if not math.isfinite(score):
                raise ValueError("Invalid relevance score")
            sources.append(Source(url=url, title=title.strip()[:200], snippet=snippet.strip()[:1000],
                                  credibility=max(0, min(1, score))))
        except (ValueError, TypeError):
            omitted = True
    if omitted or len(rows) > 60:
        errors.append("Some search results were omitted because their source metadata was invalid or exceeded safety limits.")
    controller = ResearchController()
    report = controller.report(query.strip(), deepcopy(sources))
    # Persist complete provenance within the shared Work evidence string limit.
    # Rebuild from original scores, not already quality-adjusted report sources.
    while len(report.markdown) > 18_000 and sources:
        sources.pop()
        report = controller.report(query.strip(), deepcopy(sources))
        if "The report was bounded to fit the Run evidence limit." not in errors:
            errors.append("The report was bounded to fit the Run evidence limit.")

    response: dict[str, Any] = {
        "query": report.query,
        "mode": mode,
        "search_queries": queries,
        "sources": ResearchController.serialize_sources(report.sources),
        "evidence": report.evidence,
        "citations": report.citations,
        "contradictions": report.contradictions,
        "report_markdown": report.markdown,
    }
    if errors:
        if report.sources:
            response["warnings"] = errors
        else:
            response["error"] = "; ".join(errors)
    return response
