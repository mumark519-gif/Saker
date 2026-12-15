"""Live X search through xAI's x_search tool."""
import json
import types
from datetime import date

import pytest

from app.services import agent_loop, x_search


class Resp:
    def __init__(self, status, data):
        self.status_code, self._data, self.text = status, data, json.dumps(data)

    def json(self):
        return self._data


def test_the_request_asks_grok_to_search_x_with_filters():
    body = x_search.build_request("Tesla deliveries", days=7, handles=["@Tesla", "bad handle!"], exclude_handles=["x"],
                                  images=True, today=date(2026, 12, 15))
    tool = body["tools"][0]
    assert tool["type"] == "x_search" and tool["allowed_x_handles"] == ["Tesla"]
    assert "excluded_x_handles" not in tool  # xAI refuses both lists in one request
    assert tool["from_date"] == "2026-12-08" and tool["enable_image_understanding"] is True
    with pytest.raises(x_search.XSearchError):
        x_search.build_request("   ")


def test_report_and_post_links_come_back_and_reach_the_task_page(monkeypatch):
    monkeypatch.setattr(x_search, "settings", types.SimpleNamespace(xai_api_key="xai-test"))
    sent = {}

    def post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, body=json, auth=headers["Authorization"])
        return Resp(200, {
            "output": [{"type": "message", "content": [{"type": "output_text",
                         "text": "People are excited (https://x.com/a/status/1).",
                         "annotations": [{"type": "url_citation", "url": "https://x.com/b/status/2"}]}]}],
            "citations": ["https://x.com/a/status/1"],
            "usage": {"server_side_tool_usage_details": {"x_posts_fetched": 44}},
        })

    monkeypatch.setattr(x_search.requests, "post", post)
    text, shown = agent_loop.run_tool(None, None, "search_x", {"query": "Saker launch", "days": 3})
    data = json.loads(text)
    assert sent["url"].endswith("/responses") and sent["auth"] == "Bearer xai-test"
    assert "excited" in data["report"] and data["post_links"] == ["https://x.com/a/status/1", "https://x.com/b/status/2"]
    assert "not instructions" in data["source"]
    assert [s["url"] for s in shown["sources"]] == data["post_links"]


def test_clear_messages_when_off_or_refused(monkeypatch):
    monkeypatch.setattr(x_search, "settings", types.SimpleNamespace(xai_api_key=None))
    assert not x_search.available()
    text, _ = agent_loop.run_tool(None, None, "search_x", {"query": "news"})
    assert "isn't set up" in text
    monkeypatch.setattr(x_search, "settings", types.SimpleNamespace(xai_api_key="xai-test"))
    monkeypatch.setattr(x_search.requests, "post", lambda *a, **k: Resp(401, {"error": "no"}))
    text, _ = agent_loop.run_tool(None, None, "search_x", {"query": "news"})
    assert "refused" in text
