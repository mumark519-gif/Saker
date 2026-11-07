"""Format captured evidence; retrieval belongs to the canonical tool executor.

The orchestrator passes observed web-tool results, not a new search query. This
module deliberately has no browser, search-provider or model dependencies.
"""
from datetime import datetime
from urllib.parse import urlsplit

from app.tools.tool_policy import request_tool_allowed


def build_research_context(captured):
    context = {
        "summary": "",
        "search_results": [],
        "pages": [],
        "limitations": [
            "Captured search excerpts only; no additional page reads or independent verification were performed."
        ],
    }
    if not request_tool_allowed("web_search"):
        return context
    if isinstance(captured, dict):
        status = captured.get("status", "success")
        if not isinstance(status, str) or status not in {"success", "complete", "completed"} or captured.get("success") is False:
            return context
        captured = captured.get("output", captured)
    retrieved_at = captured.get("retrieved_at") if isinstance(captured, dict) else None
    try:
        if not isinstance(retrieved_at, str) or len(retrieved_at) > 50 or datetime.fromisoformat(retrieved_at).utcoffset() is None:
            retrieved_at = None
    except ValueError:
        retrieved_at = None
    if isinstance(captured, dict):
        captured = captured.get("results", [])
    if not isinstance(captured, (list, tuple)):
        return context
    seen = set()
    for item in captured[:20]:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        if not isinstance(url, str) or len(url) > 2048 or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
            continue
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
                continue
            parsed.port  # Reject invalid ports without performing any network lookup.
        except ValueError:
            continue
        if url in seen:
            continue
        seen.add(url)
        context["search_results"].append({
            "url": url,
            "title": item["title"][:300] if isinstance(item.get("title"), str) else "",
            "content": item["content"][:2000] if isinstance(item.get("content"), str) else "",
            **({"retrieved_at": retrieved_at} if retrieved_at else {}),
        })
    return context
