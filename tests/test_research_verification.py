from copy import deepcopy

import pytest

from app.services.research_operation import perform_research
from app.services.research_verification import verify_research


def _report():
    return perform_research("Observed adoption", "quick", search=lambda query: {"results": [{
        "url": "https://example.gov/data", "title": "Survey", "content": "Measured adoption was 42%.",
    }]})


def test_verifier_checks_provenance_without_claiming_full_source_fact_check():
    verified = verify_research(_report())
    assert verified["verified"]
    assert "not independently verified" in verified["scope"]


def test_search_adapter_passes_bounded_timeout_to_provider(monkeypatch):
    from app.tools.web_search import web_search_tool
    observed = []
    class Provider:
        def __init__(self, *, timeout):
            observed.append(timeout)
        def search(self, query):
            return {"results": [], "query": query}
    monkeypatch.setattr("app.tools.tavily_provider.TavilyProvider", Provider)
    web_search_tool("Timeout test", timeout_seconds=2.5)
    web_search_tool("Timeout cap", timeout_seconds=300)
    assert observed == [2.5, 30.0]


def test_malformed_provider_metadata_does_not_discard_valid_evidence():
    report = perform_research("Question", "quick", search=lambda query: {"results": [
        {"url": "https://example.gov/good", "content": "Valid excerpt", "score": 0},
        {"url": "javascript:alert(1)", "content": "Unsafe source"},
        {"url": "https://example.test/bad-score", "content": "Invalid score", "score": "NaN"},
        {"url": "https://token:private-secret@example.test/data", "content": "Credential link"},
        {"url": "https://example.test/bad-type", "content": {"unexpected": "object"}},
    ]})
    assert report["citations"] == ["https://example.gov/good"]
    assert report["sources"][0]["credibility"] < 0.5  # Zero is a real provider score.
    assert report["warnings"] and "private-secret" not in str(report)
    assert verify_research(report)["verified"]


def test_large_reports_keep_complete_citations_within_persisted_evidence_limit():
    rows = [{"url": f"https://example.gov/source/{index}", "title": f"Source {index}",
             "content": "Substantive observed excerpt. " * 100, "score": 0.4} for index in range(60)]
    report = perform_research("Large report", "quick", search=lambda query: {"results": rows})
    assert 0 < len(report["sources"]) < 60
    assert len(report["report_markdown"]) <= 18_000
    assert report["warnings"] and verify_research(report)["verified"]
    assert max(source["credibility"] for source in report["sources"]) < 0.9


@pytest.mark.parametrize("mutation", ["citation", "excerpt", "link", "empty", "unsafe", "credentials"])
def test_verifier_rejects_invented_or_missing_research_provenance(mutation):
    result = deepcopy(_report())
    if mutation == "citation":
        result["citations"] = ["https://different.test/invented"]
    elif mutation == "excerpt":
        result["evidence"][0]["excerpt"] = "Invented claim"
    elif mutation == "link":
        result["report_markdown"] = result["report_markdown"].replace("https://example.gov/data", "")
    elif mutation == "empty":
        result["sources"][0]["snippet"] = ""
    elif mutation == "unsafe":
        result["sources"][0]["url"] = "javascript:alert(1)"
    elif mutation == "credentials":
        result["sources"][0]["url"] = "https://token:secret@example.gov/data"
    assert not verify_research(result)["verified"]
