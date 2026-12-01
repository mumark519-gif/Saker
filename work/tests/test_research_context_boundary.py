"""Context formatting must not perform another unapproved retrieval."""
import pytest

from app.agents.research_engine import build_research_context
from app.tools.tool_policy import request_tool_scope


def test_research_context_uses_only_captured_tool_results(monkeypatch):
    from app.tools.tavily_provider import TavilyProvider

    calls = []
    def unexpected_search(*args, **kwargs):
        calls.append("search")
        raise RuntimeError("Controlled unexpected retrieval")
    monkeypatch.setattr(TavilyProvider, "search", unexpected_search)
    captured = {"status": "success", "output": {"results": [
        {"url": "https://example.com/source", "title": "Captured source", "content": "Captured excerpt"},
    ]}}
    try:
        result = build_research_context(captured)
    except Exception:
        result = None
    assert calls == [], "Formatting captured evidence must never search again"
    assert result["search_results"][0]["content"] == "Captured excerpt"
    assert result["pages"] == []  # Search snippets are not observed page reads.


@pytest.mark.parametrize("captured", [None, "a query is not evidence", [],
    {"status": "error", "output": {"results": [{"url": "https://example.com"}]}},
    {"success": False, "results": [{"url": "https://example.com"}]},
    {"output": {"results": "malformed"}},
])
def test_absent_failed_or_malformed_results_do_not_become_evidence(captured):
    result = build_research_context(captured)
    assert result["search_results"] == []
    assert result["summary"] == "" and result["pages"] == []


def test_only_safe_bounded_deduplicated_source_fields_are_preserved():
    sources = [None, {"url": "javascript:alert(1)"},
               {"url": "https://user:secret@example.com/private"},
               {"url": "https://[invalid"}, {"url": "https://example.com:bad"},
               {"url": "https://example.com/a b"},
               {"url": "https://example.com/source", "title": "t" * 500, "content": "c" * 4000,
                "raw_content": "must not be included", "verified": True},
               {"url": "https://example.com/source", "content": "duplicate"}]
    result = build_research_context({"results": sources})
    assert result["search_results"] == [{"url": "https://example.com/source", "title": "t" * 300, "content": "c" * 2000}]
    assert len(build_research_context([{"url": f"https://example.com/{i}"} for i in range(50)])["search_results"]) == 20
    assert "independent verification" in result["limitations"][0]


def test_restricted_request_does_not_reintroduce_external_context():
    with request_tool_scope("Use only my uploaded files"):
        assert build_research_context({"results": [{"url": "https://example.com"}]})["search_results"] == []


def test_query_text_never_triggers_a_search_from_the_formatter(monkeypatch):
    from app.tools.tavily_provider import TavilyProvider

    calls = []
    def unexpected(*_, **__):
        calls.append("search")
        raise RuntimeError("Controlled retrieval sentinel")
    monkeypatch.setattr(TavilyProvider, "search", unexpected)
    assert build_research_context("Latest news today")["search_results"] == []
    assert calls == []
