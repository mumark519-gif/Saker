"""Perplexity-level research tools: several searches at once with filters, and scholarly papers."""
from __future__ import annotations

import json

from app.services import agent_loop, scholar


def test_several_queries_run_together_merge_and_pass_filters(monkeypatch):
    calls = []

    def fake(query, **options):
        calls.append((query, options))
        return {"results": [{"title": f"{query} page", "url": f"https://a.example/{query.replace(' ', '-')}", "content": "x"},
                            {"title": "Shared", "url": "https://shared.example/report/", "content": "y"}],
                "images": []}

    monkeypatch.setattr(agent_loop, "search_web", fake)
    text, shown = agent_loop.run_tool(None, None, "web_search", {
        "query": "solar prices 2026", "queries": ["solar panel cost pakistan", "solar prices 2026"],
        "recency": "month", "domains": ["https://www.nepra.org.pk/x", "bad domain"], "exclude": ["pinterest.com"]})
    results = json.loads(text)
    assert [q for q, _ in calls] == ["solar prices 2026", "solar panel cost pakistan"]  # duplicates dropped, the main query first
    assert calls[0][1] == {"recency": "month", "domains": ["nepra.org.pk"], "exclude": ["pinterest.com"]}
    assert [r["url"] for r in results].count("https://shared.example/report/") == 1  # the same page once
    assert {r["query"] for r in results} == {"solar prices 2026", "solar panel cost pakistan"}
    assert "solar prices 2026 · solar panel cost pakistan" == shown["summary"]


def test_one_failed_search_does_not_sink_the_rest(monkeypatch):
    def flaky(query, **options):
        if "bad" in query:
            raise RuntimeError("rate limit")
        return [{"title": "ok", "url": "https://ok.example", "content": "fine"}]

    monkeypatch.setattr(agent_loop, "search_web", flaky)
    text, _ = agent_loop.run_tool(None, None, "web_search", {"queries": ["bad one", "good one"]})
    assert json.loads(text)[0]["url"] == "https://ok.example"


def test_papers_come_back_with_abstract_citations_and_open_links():
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"results": [{
                "display_name": "Metformin and longevity", "publication_year": 2024, "cited_by_count": 312,
                "authorships": [{"author": {"display_name": n}} for n in ["A. Khan", "B. Lee", "C. Diaz", "D. Roy"]],
                "primary_location": {"source": {"display_name": "Nature Aging"}},
                "open_access": {"oa_url": "https://oa.example/paper.pdf"}, "doi": "https://doi.org/10.1/abc",
                "abstract_inverted_index": {"We": [0], "studied": [1], "aging.": [2]}, "type": "article"}]}

    seen = {}

    def get(url, params, timeout):
        seen.update(params)
        return Response()

    papers = scholar.search("metformin aging", from_year=2020, sort="citations", get=get)
    assert seen["filter"] == "is_retracted:false,from_publication_date:2020-01-01" and seen["sort"] == "cited_by_count:desc"
    assert papers[0] == {"title": "Metformin and longevity", "year": 2024, "authors": "A. Khan, B. Lee, C. Diaz et al.",
                         "venue": "Nature Aging", "cited_by": 312, "url": "https://oa.example/paper.pdf",
                         "doi": "https://doi.org/10.1/abc", "open_access": True, "type": "article", "abstract": "We studied aging."}
