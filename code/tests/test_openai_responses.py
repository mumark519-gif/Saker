"""GPT-6 models refuse function tools on Chat Completions while reasoning, so Saker calls the Responses API."""
import asyncio

import httpx

from app.ai import adapters


def test_openai_tools_go_through_the_responses_api(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            seen["url"], seen["body"] = url, json
            return httpx.Response(200, json={
                "status": "completed",
                "output": [
                    {"type": "reasoning", "summary": []},
                    {"type": "message", "content": [{"type": "output_text", "text": "Reading it now."}]},
                    {"type": "function_call", "call_id": "c1", "name": "read_file", "arguments": '{"path": "a.py"}'},
                ],
                "usage": {"input_tokens": 120, "output_tokens": 30},
            })

    monkeypatch.setattr(adapters.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(adapters, "provider_key", lambda provider: "sk-test")
    tools = [{"type": "function", "function": {"name": "read_file", "description": "Read a file",
                                               "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}}]
    result = asyncio.run(adapters._openai_chat("openai:gpt-6.2-astra", "gpt-6.2-astra",
                                               [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Open a.py"}],
                                               0.2, tools=tools))
    assert seen["url"] == "https://api.openai.com/v1/responses"
    body = seen["body"]
    assert "messages" not in body and "reasoning_effort" not in body
    assert body["input"][1] == {"role": "user", "content": "Open a.py"}
    assert body["tools"][0]["name"] == "read_file" and body["tools"][0]["strict"] is False
    assert result.text == "Reading it now." and result.tool_calls == [{"name": "read_file", "args": {"path": "a.py"}}]
    assert (result.tokens_in, result.tokens_out) == (120, 30)


def test_gemini_gets_system_text_as_a_system_instruction(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            seen["url"], seen["body"], seen["headers"] = url, json, headers
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Hi."}]}}],
                                              "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2}})

    monkeypatch.setattr(adapters.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(adapters, "provider_key", lambda provider: "AIza-test")
    result = asyncio.run(adapters._google_chat("google:gemini-4-neon", "gemini-4-neon",
                                               [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hello"}], 0.2))
    assert seen["url"].endswith("/models/gemini-4-neon:generateContent")
    # The key goes in a header, never in the URL (URLs end up in logs).
    assert seen["headers"] == {"x-goog-api-key": "AIza-test"} and "AIza" not in seen["url"]
    assert seen["body"]["systemInstruction"] == {"parts": [{"text": "Be brief."}]}
    assert seen["body"]["contents"] == [{"role": "user", "parts": [{"text": "Hello"}]}]
    assert result.text == "Hi."
