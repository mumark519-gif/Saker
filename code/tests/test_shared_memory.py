from app.services import shared_memory


def test_agent_gets_memory_tools_and_prompt_only_when_saker_memory_is_on(monkeypatch):
    calls = []
    monkeypatch.setattr(shared_memory, "configured", lambda: True)

    class R:
        status_code = 200

        def __init__(self, data):
            self._data = data

        def json(self):
            return self._data

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append(("get", url, params))
        return R({"enabled": True, "prompt": "\n\nWhat you remember about this person:\n- Prefers TypeScript", "items": []})

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(("post", url, json))
        return R({"ok": True, "text": json.get("fact")})

    monkeypatch.setattr(shared_memory.httpx, "get", fake_get)
    monkeypatch.setattr(shared_memory.httpx, "post", fake_post)
    shared_memory._cache.clear()
    assert "Prefers TypeScript" in shared_memory.prompt("dev@example.com")
    assert [s["name"] for s in shared_memory.tool_specs("dev@example.com")] == ["remember", "forget"]
    assert shared_memory.run("dev@example.com", "remember", {"fact": "Uses pnpm"})["ok"] is True
    assert calls[-1][1].endswith("/api/internal/memory/remember")


def test_no_memory_when_saker_is_not_connected(monkeypatch):
    monkeypatch.setattr(shared_memory, "configured", lambda: False)
    shared_memory._cache.clear()
    assert shared_memory.prompt("dev@example.com") == "" and shared_memory.tool_specs("dev@example.com") == []
