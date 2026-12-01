"""Deterministic provenance checks, not a claim of full-source fact checking."""
from collections.abc import Mapping
from urllib.parse import urlsplit


def verify_research(result: object) -> dict:
    data = result if isinstance(result, Mapping) else {}
    sources = data.get("sources")
    evidence = data.get("evidence")
    citations = data.get("citations")
    report = data.get("report_markdown")
    sources = sources if isinstance(sources, list) else []
    evidence = evidence if isinstance(evidence, list) else []
    citations = citations if isinstance(citations, list) else []
    report = report if isinstance(report, str) else ""
    checks = []

    def require(name: str, passed: bool):
        checks.append({"name": name, "passed": bool(passed)})

    urls = [source.get("url") if isinstance(source, Mapping) else None for source in sources]
    safe_urls = True
    for url in urls:
        try:
            parsed = urlsplit(url) if isinstance(url, str) else None
            safe_urls = safe_urls and bool(parsed and parsed.scheme in {"http", "https"}
                                          and parsed.hostname and not parsed.username and not parsed.password)
        except ValueError:
            safe_urls = False
    require("public source links", bool(urls) and safe_urls)
    require("unique sources", len(set(str(url) for url in urls)) == len(urls))
    require("citations match observed sources", bool(urls) and citations == urls)
    require("report preserves source links", bool(report) and all(isinstance(url, str) and url in report for url in urls))
    grounded = len(evidence) == len(sources) and bool(sources)
    for index, source in enumerate(sources):
        item = evidence[index] if index < len(evidence) else None
        if not isinstance(source, Mapping) or not isinstance(item, Mapping):
            grounded = False
            continue
        excerpt = source.get("snippet")
        grounded = grounded and bool(isinstance(excerpt, str) and excerpt.strip()
                                     and item.get("url") == source.get("url")
                                     and item.get("excerpt") == excerpt
                                     and excerpt.strip() in report)
    require("report findings match observed excerpts", grounded)
    return {"verified": all(check["passed"] for check in checks), "checks": checks,
            "scope": "Search-excerpt provenance and report consistency; full-source claims are not independently verified."}
