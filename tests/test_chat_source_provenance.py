"""Only observed successful web-tool results may become Chat source metadata."""
import json
from types import SimpleNamespace

import pytest

from app.services import chat_service


def observed():
    return {"execution": {"tool_results": {"web": {
        "status": "success", "output": {"results": [
            {"url": "https://example.com/observed", "title": "Observed source", "content": "Captured excerpt"}
        ]}
    }}}}


def test_citations_come_from_captured_tool_output_not_model_claims():
    assert chat_service._captured_citations(observed()) == ["https://example.com/observed"]
    assert chat_service._captured_citations({"citations": ["https://example.com/invented"]}) == []


@pytest.mark.parametrize("status", ["failed", "error", "blocked", "running"])
def test_failed_or_unexecuted_tools_have_no_sources(status):
    captured = observed()
    captured["execution"]["tool_results"]["web"]["status"] = status
    assert chat_service._captured_sources(captured) == []


def test_source_receipts_are_bounded_safe_and_respect_restrictions():
    captured = observed()
    captured["execution"]["tool_results"]["web"]["output"]["results"] = [
        {"url": "javascript:alert(1)"}, {"url": "https://user:secret@example.com"},
        *[{"url": f"https://example.com/{i}", "title": "文" * 300, "content": "文" * 2000} for i in range(30)],
    ]
    sources = chat_service._captured_sources(captured)
    assert 0 < len(sources) <= 8
    assert len(json.dumps(sources)) <= 7000
    assert all(item["url"].startswith("https://example.com/") for item in sources)
    captured["request_context"] = {"source_policy": "files_only"}
    assert chat_service._captured_sources(captured) == []


def test_retrieval_time_is_preserved_without_becoming_a_freshness_attestation():
    captured = observed()
    payload = captured["execution"]["tool_results"]["web"]["output"]
    payload["retrieved_at"] = "2026-10-16T10:00:00+00:00"
    assert chat_service._captured_sources(captured)[0]["retrieved_at"] == payload["retrieved_at"]
    payload["retrieved_at"] = "2026-10-16"  # No timezone: not a valid server receipt.
    assert "retrieved_at" not in chat_service._captured_sources(captured)[0]
    captured["execution"]["tool_results"]["web"]["status"] = ["success"]
    assert chat_service._captured_sources(captured) == []


def test_search_adapter_records_observation_time_without_attesting_article_freshness(monkeypatch):
    from datetime import datetime, timezone

    from app.tools import tavily_provider

    monkeypatch.setattr(tavily_provider.requests, "post", lambda *_, **__: SimpleNamespace(
        status_code=200, raise_for_status=lambda: None,
        json=lambda: {"results": [{"url": "https://example.com", "content": "Old article excerpt"}]},
    ))
    before = datetime.now(timezone.utc)
    result = tavily_provider.TavilyProvider(api_key="controlled-test-only").search("query")
    timestamp = datetime.fromisoformat(result["retrieved_at"])
    assert before <= timestamp <= datetime.now(timezone.utc)
    assert timestamp.utcoffset() is not None
    assert "verified" not in result and "published_at" not in result


@pytest.mark.parametrize("endpoint", ["/chat", "/chat-stream"])
@pytest.mark.parametrize("incognito", [False, True])
def test_sources_survive_response_and_owned_history_but_not_incognito(
    client, db_session, monkeypatch, endpoint, incognito,
):
    from test_finance_api import _auth

    from app.models import Conversation

    username, headers = _auth(client)
    chat_id = client.post("/create_chat", headers=headers, json={"title": "Source receipts"}).json()["chat_id"]
    monkeypatch.setattr(chat_service, "create_plan", lambda *_: {})
    monkeypatch.setattr(chat_service, "search_memories", lambda *_: [])
    monkeypatch.setattr(chat_service, "search_documents", lambda *_: [])
    monkeypatch.setattr(chat_service, "save_memories", lambda **_: None)
    monkeypatch.setattr(chat_service, "update_chat_title", lambda **_: None)
    monkeypatch.setattr(chat_service, "orchestrate", lambda **_: {**observed(), "synthesis_prompt": "Captured source prompt"})
    decision = SimpleNamespace(provider="falcon", model="controlled")
    monkeypatch.setattr(chat_service.model_router, "generate_with_meta", lambda *_, **__: ("A variable stores a value.", decision))
    monkeypatch.setattr(chat_service.model_router, "choose", lambda *_, **__: decision)
    monkeypatch.setattr(chat_service.model_router, "stream", lambda *_, **__: iter(["A variable ", "stores a value."]))
    response = client.post(endpoint, headers=headers, json={
        "chat_id": chat_id, "message": "Explain a variable", "incognito": incognito,
    })
    assert response.status_code == 200, response.text
    expected = chat_service._captured_sources(observed())
    if endpoint.endswith("stream"):
        line = next(line for line in response.text.splitlines() if line.startswith("__SOURCES__"))
        assert json.loads(line.removeprefix("__SOURCES__")) == expected
        assert response.text.split("\n", 2)[2] == "A variable stores a value."
    else:
        assert response.json()["sources"] == expected
        assert response.json()["response"] == "A variable stores a value."
    history = client.get(f"/chat/{chat_id}", headers=headers).json()
    if incognito:
        assert history == []
        assert db_session.query(Conversation).filter_by(username=username).count() == 0
    else:
        assert history[-1]["role"] == "assistant"
        assert history[-1]["message"] == "A variable stores a value."
        assert history[-1]["sources"] == expected
        _, outsider = _auth(client)
        assert client.get(f"/chat/{chat_id}", headers=outsider).json() == []
