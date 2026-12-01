from fastapi import HTTPException

from app.services import work_browser
from app.tools import tool_manager
from app.tools.tool_manager import execute_tools
from app.tools.tool_registry import registry


def test_execute_web_tool():

    results = execute_tools(
        "pytestuser",
        "Latest AI news today"
    )

    assert "web" in results


def test_work_can_limit_retryable_tool_to_one_provider_invocation(monkeypatch):
    tool_manager.register_default_tools()
    definition = registry.get("web_search")
    calls = []

    def failing(*, username, query):
        calls.append((username, query))
        raise RuntimeError("provider failed")

    monkeypatch.setattr(definition, "executor", failing)
    result = tool_manager.execute_tool(
        "pytestuser", "web_search", "Current market news", attempt_limit=1,
    )
    assert result["status"] == "error"
    assert result["attempts"] == 1
    assert len(calls) == 1


def test_browser_tool_failure_is_not_reported_as_page_content(monkeypatch):
    def failing(_url):
        raise HTTPException(502, "page unavailable")

    monkeypatch.setattr(work_browser, "fetch", failing)
    result = tool_manager.execute_tool(
        "pytestuser", "browser", "https://example.com/", approved=True,
        attempt_limit=1,
    )
    assert result["status"] == "error"
    assert result["attempts"] == 1
    assert result["output"] is None


def test_browser_tool_rejects_private_network_url():
    result = tool_manager.execute_tool(
        "pytestuser", "browser", "http://127.0.0.1/", approved=True,
        attempt_limit=1,
    )
    assert result["status"] == "error"
    assert result["output"] is None
