from __future__ import annotations


def web_search_tool(query: str, *, timeout_seconds: float = 30.0):
    """Search the public web through the configured search provider."""
    if not query or not query.strip():
        return []
    try:
        from app.tools.tavily_provider import TavilyProvider
        provider = TavilyProvider(timeout=max(0.1, min(30.0, timeout_seconds)))
        return provider.search(query)
    except Exception as exc:
        return {
            "success": False,
            "error": f"Web search is unavailable: {exc}",
            "output": [],
        }


# Canonical compatibility alias used by the research pipeline.
web_search = web_search_tool
