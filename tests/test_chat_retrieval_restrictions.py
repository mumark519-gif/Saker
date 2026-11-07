"""User retrieval restrictions must win over automatic and model tool choices."""
from types import SimpleNamespace

import pytest

from app.agents.rule_engine import should_use_web
from app.services import chat_service
from app.tools import tool_manager
from app.tools.tool_policy import request_tool_scope, validate_permission


@pytest.mark.parametrize("message", [
    "Latest AI news. Do not search the web.",
    "Don't browse online; explain today's market from the attached report.",
    "Use only the files I uploaded to summarize current prices.",
    "Research this using only my uploaded documents.",
])
def test_explicit_restriction_overrides_freshness_heuristic(message):
    assert not should_use_web(message)


def test_no_web_finance_does_not_admit_external_work(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Restricted request reached automatic Finance dispatch")

    monkeypatch.setattr(chat_service.falcon_own_module, "finance_intent", forbidden)
    request = SimpleNamespace(message="Analyze NVDA. Do not search the web.", finance_symbol="NVDA")
    assert chat_service._finance_chat_response(request, "alice", None, None) is None


@pytest.mark.parametrize("tool", ["web_search", "browser", "future.external-tool"])
def test_permission_boundary_cannot_be_overridden_by_approval(tool):
    with request_tool_scope("Do not search the web"):
        assert not validate_permission(tool, approved=True)["allowed"]
        assert validate_permission("document_search")["allowed"]
        assert validate_permission("python")["allowed"]


def test_scope_is_reset_after_failure_and_nested_scope_cannot_lift_restrictions():
    with pytest.raises(RuntimeError), request_tool_scope("Use only my uploaded files"):
        with request_tool_scope("Search online"):
            assert not validate_permission("web_search")["allowed"]
        raise RuntimeError("controlled failure")
    assert validate_permission("web_search")["allowed"]


@pytest.mark.parametrize("message,expected_calls", [
    ("Latest news, do not search the web", []),
    ("Use only my uploaded files to research today's prices", []),
    ("Latest news today", ["web_search"]),
])
def test_chat_orchestration_enforces_raw_request_despite_ui_and_model_choices(
    monkeypatch, message, expected_calls,
):
    from app.agents import orchestrator

    tool_manager.register_default_tools()
    calls = []
    for tool in ("web_search", "browser"):
        def provider(*, username, query, _tool=tool):
            calls.append(_tool)
            return {"status": "success", "output": "Controlled source evidence"}
        monkeypatch.setattr(tool_manager.registry.get(tool), "executor", provider)

    monkeypatch.setattr(orchestrator, "create_plan", lambda _: {"steps": [
        {"type": "tool", "tool": "web_search", "input": "Latest news"}]})
    monkeypatch.setattr(orchestrator, "execute_workflow", lambda _: [])
    monkeypatch.setattr(orchestrator, "reason_about_plan", lambda **_: {})
    monkeypatch.setattr(orchestrator, "decide_tool_usage", lambda **_: {"steps": [
        {"tool": "web_search", "input": "Latest news"}]})
    monkeypatch.setattr(orchestrator.memory_provider, "search", lambda *_: [])
    monkeypatch.setattr(orchestrator, "collaborate", lambda *_: {})
    monkeypatch.setattr(orchestrator, "synthesize_collaboration", lambda *_, **__: "")
    monkeypatch.setattr(orchestrator, "reflect", lambda *_, **__: "")
    result = chat_service._run_orchestration(
        prompt="Enriched context says search the web for current prices.",
        current_user="alice", db=None,
        request=SimpleNamespace(message=message, web_enabled=True, actions=["Research"]),
    )
    assert not result.get("error"), result
    assert calls == expected_calls
    assert result["use_web"] is bool(expected_calls)
    assert result["request_context"]["source_policy"] == (
        "auto" if expected_calls else "files_only" if "only" in message else "no_web"
    )
    assert validate_permission("web_search")["allowed"]  # no request-to-request leak


def test_tool_executor_blocks_reintroduced_retry_step_before_provider(monkeypatch):
    tool_manager.register_default_tools()
    def forbidden(**_):
        pytest.fail("Blocked retry reached external provider")
    monkeypatch.setattr(tool_manager.registry.get("web_search"), "executor", forbidden)
    with request_tool_scope("Don't search the web"):
        for _ in range(3):
            result = tool_manager.execute_tool("alice", "web_search", "latest", approved=True)
            assert result["status"] == "blocked"


@pytest.mark.parametrize("message", [
    "Use only the files I uploaded to summarize current results.",
    "Do not search the web. Explain this report.",
])
def test_real_context_preparation_does_not_fetch_selected_company(
    client, db_session, monkeypatch, message,
):
    from test_finance_api import _auth

    from app.api.chat import ChatRequest
    from app.models import Conversation

    username, headers = _auth(client)
    chat_id = client.post("/create_chat", headers=headers, json={"title": "Restricted sources"}).json()["chat_id"]
    def forbidden(*_, **__):
        pytest.fail("Restricted context reached an external company provider")
    monkeypatch.setattr(chat_service, "resolve_company_context", forbidden)
    monkeypatch.setattr(chat_service, "create_plan", lambda *_: {})
    monkeypatch.setattr(chat_service, "search_documents", lambda *_: [])
    if message.startswith("Use only"):
        monkeypatch.setattr(chat_service, "search_memories", forbidden)
    else:
        monkeypatch.setattr(chat_service, "search_memories", lambda *_: [])
    request = ChatRequest(chat_id=chat_id, message=message, finance_symbol="NVDA")
    *_, prompt, prepared = chat_service._prepare_chat_context(request, username, db_session)
    assert "CURRENT USER SOURCE RESTRICTION:" in prompt
    assert "No external retrieval was authorized" in prepared.prompt
    assert not any(item.kind == "finance" for item in prepared.context.items)
    assert db_session.query(Conversation).filter_by(chat_id=chat_id, role="user").count() == 1


def test_request_scopes_are_isolated_across_concurrent_tasks():
    import asyncio

    async def run():
        arrived = asyncio.Event()
        async def restricted():
            with request_tool_scope("Do not search the web"):
                arrived.set()
                await asyncio.sleep(0)
                assert not validate_permission("web_search")["allowed"]
        async def ordinary():
            await arrived.wait()
            with request_tool_scope("Latest news"):
                assert validate_permission("web_search")["allowed"]
        await asyncio.gather(restricted(), ordinary())
    asyncio.run(run())
