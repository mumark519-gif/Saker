import asyncio

from app.ai import adapters


def test_clean_text_drops_bytes_providers_reject():
    assert adapters.clean_text("a\x00b") == "ab"
    bad = "file-\udcff.txt"
    out = adapters.clean_text(bad)
    out.encode("utf-8")  # no lone surrogate left
    assert out.startswith("file-")


def test_empty_messages_get_text():
    msgs = adapters.clean_messages([{"role": "user", "content": ""}, {"role": "assistant", "content": None}])
    assert all(m["content"] for m in msgs)


def test_tool_names_are_valid_unique_and_map_back():
    tools = [
        {"type": "function", "function": {"name": "mcp:git hub:search.repos", "parameters": {"type": "object", "properties": {"q": {"type": "array"}}, "$schema": "x"}}},
        {"type": "function", "function": {"name": "mcp:git_hub:search_repos", "parameters": {"type": "object"}}},
        {"type": "function", "function": {"name": "read_file", "parameters": {"type": "object"}}},
    ]
    cleaned, back = adapters.clean_tools(tools)
    names = [t["function"]["name"] for t in cleaned]
    assert len(set(names)) == 3
    assert all(adapters._TOOL_NAME_RE.search(n) is None and len(n) <= 64 for n in names)
    assert back[names[0]] == "mcp:git hub:search.repos"
    params = cleaned[0]["function"]["parameters"]
    assert "$schema" not in params and params["properties"]["q"]["items"] == {}


def test_bad_server_tool_does_not_break_the_answer(monkeypatch):
    seen = []

    async def fake_complete(mid, messages, *, tools=None, temperature=0.2):
        seen.append([t["function"]["name"] for t in tools or []])
        if any(n.startswith("mcp:") for n in seen[-1]):
            raise adapters.ProviderError("Anthropic error 400: invalid tool")
        return adapters.CompletionResult(text="ok", model_id=mid, tokens_in=1, tokens_out=1, provider="anthropic")

    monkeypatch.setattr(adapters, "complete", fake_complete)
    monkeypatch.setattr("app.ai.registry.fallback_model_ids", lambda m: [m])
    tools = [{"type": "function", "function": {"name": "mcp:s:t"}}, {"type": "function", "function": {"name": "read_file"}}]
    result = asyncio.run(adapters.complete_with_fallback("anthropic:claude-opus-5-5", [{"role": "user", "content": "hi"}], tools=tools))
    assert result.text == "ok" and seen[-1] == ["read_file"]


def test_free_plan_answers_in_code_without_changing_files(auth_client, monkeypatch):
    from app.agent import engine
    from app.ai.adapters import CompletionResult
    from app.db import SessionLocal
    from app.models import AgentSurface, AgentTask, AgentTaskStatus, Project, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="Site", description="")
        db.add(project)
        db.commit()
        task = AgentTask(user_id=user.id, project_id=project.id, surface=AgentSurface.agent, goal="Build a website",
                         status=AgentTaskStatus.queued, model_id="openai:gpt-4o-mini", context={"mode": "agent"})
        db.add(task)
        db.commit()
        task_id = task.id

    seen = {}

    async def fake(model_id, messages, tools=None):
        seen["tools"] = [t["function"]["name"] for t in tools or []]
        seen["system"] = messages[0]["content"]
        return CompletionResult(text="Here is the code.", model_id=model_id, tokens_in=1, tokens_out=1, provider="openai")

    monkeypatch.setattr(engine, "complete_with_fallback", fake)
    with SessionLocal() as db:
        asyncio.run(engine.run_agent_task(db, task_id))
    assert "write_file" not in seen["tools"] and "run_terminal" not in seen["tools"]
    assert "Saker Free" in seen["system"]


def test_out_of_credit_moves_to_the_other_provider(monkeypatch):
    from app.ai import registry

    registry._down.clear()
    monkeypatch.setattr(registry, "provider_configured", lambda provider: True)
    tried = []

    async def fake_complete(mid, messages, *, tools=None, temperature=0.2):
        tried.append(mid)
        if mid.startswith("anthropic:"):
            raise adapters.ProviderError("Anthropic error 400: Your credit balance is too low to access the Anthropic API.")
        return adapters.CompletionResult(text="ok", model_id=mid, tokens_in=1, tokens_out=1, provider="openai")

    monkeypatch.setattr(adapters, "complete", fake_complete)
    result = asyncio.run(adapters.complete_with_fallback("anthropic:claude-sonnet-5-5", [{"role": "user", "content": "hi"}]))
    assert result.model_id == "openai:gpt-6.2-sol" and tried[:2] == ["anthropic:claude-sonnet-5-5", "openai:gpt-6.2-sol"]
    assert registry.is_down("anthropic")
    # Auto now skips the provider that ran out.
    assert registry.route_model_id("routine").startswith("openai:")
    tried.clear()
    asyncio.run(adapters.complete_with_fallback("anthropic:claude-opus-5-5", [{"role": "user", "content": "hi"}]))
    assert tried[0] == "openai:gpt-6.2-sol"  # a Max-only model is never a stand-in
    registry._down.clear()
