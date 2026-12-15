"""Perplexity-style answers: numbered citations and follow-ups are asked for; search pictures reach the answer."""
from app.services import agent_loop


def test_web_search_passes_pictures_to_the_answer(monkeypatch):
    monkeypatch.setattr(agent_loop, "search_web", lambda q: {
        "results": [{"title": "A", "url": "https://a.example", "content": "text"}],
        "images": [{"url": "https://img.example/1.jpg", "description": "A bridge"}, "http://insecure.example/2.jpg",
                   "https://img.example/1.jpg", "https://img.example/3.png"],
    })
    _, shown = agent_loop.run_tool(None, None, "web_search", {"query": "golden gate"})
    assert shown["images"] == [{"url": "https://img.example/1.jpg", "alt": "A bridge"},
                               {"url": "https://img.example/3.png", "alt": ""}]
    assert shown["sources"][0]["url"] == "https://a.example"


def test_old_style_results_still_work(monkeypatch):
    monkeypatch.setattr(agent_loop, "search_web", lambda q: [{"title": "A", "url": "https://a.example", "content": "x"}])
    _, shown = agent_loop.run_tool(None, None, "web_search", {"query": "x"})
    assert "images" not in shown and shown["sources"][0]["url"] == "https://a.example"


def test_the_agent_is_told_to_cite_by_number_and_suggest_follow_ups():
    text = agent_loop.__dict__.get("RESEARCH_PLAYBOOK", "")
    source = open(agent_loop.__file__, encoding="utf-8").read()
    assert "[1](url)" in text
    assert "```followups" in source and "Number sources 1, 2, 3" in source
