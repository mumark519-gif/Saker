from __future__ import annotations


def web_search_tool(query: str):
    """Search the web when Tavily is configured; otherwise return a safe status."""
    if not query or not query.strip():
        return []
    try:
        from app.tools.providers.tavily import TavilyProvider
        provider = TavilyProvider()
        return provider.search(query)
    except Exception:
        return {
            "success": False,
            "error": (
                "Web search is unavailable. Check the server's TAVILY_API_KEY "
                "configuration and provider availability, then try again."
            ),
            "output": [],
        }
