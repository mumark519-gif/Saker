from app.tools.registry import (
    get_tool,
)
from app.tools.tool_manager import register_default_tools
from app.tools.tool_registry import registry
from app.tools.tool_selector import (
    select_tools,
)


def test_web_tool_registered():

    assert (
        get_tool("web_search")
        is not None
    )


def test_get_tool_repairs_partial_default_registry(monkeypatch):
    register_default_tools()
    python_definition = registry.get("python")
    monkeypatch.setattr(registry, "_tools", {"python": python_definition})
    assert get_tool("web_search") is not None


def test_web_tool_selected():

    tools = select_tools(
        "What is the latest AI news today?"
    )

    assert (
        "web_search"
        in tools
    )


def test_web_failure_does_not_disclose_provider_exception(monkeypatch):
    from app.tools.tavily_provider import TavilyProvider
    from app.tools.web_search_tool import web_search_tool

    def failing(*_, **__):
        raise RuntimeError("private-provider-credential-marker and private request payload")
    monkeypatch.setattr(TavilyProvider, "search", failing)
    result = web_search_tool("Latest news")
    assert result["success"] is False and result["output"] == []
    assert "private-provider-credential-marker" not in str(result)
    assert "private request payload" not in str(result)
    assert "unavailable" in result["error"].lower()
