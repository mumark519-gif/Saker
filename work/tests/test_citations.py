"""Only real sources: Saker's answers keep a numbered citation only when its page came back from a tool."""
from __future__ import annotations

from auth_support import _auth
from test_media_editing import FakeModel, _tool

from app.services import agent_loop, citations


def test_normalize_treats_spellings_of_one_page_alike():
    a = citations.normalize("https://www.Example.com/Report/?utm_source=x&b=2&a=1#part")
    assert a == citations.normalize("http://example.com/Report?a=1&b=2")
    assert citations.normalize("not a url") == ""
    known = citations.Known(["https://site.example/news/story?id=4"])
    assert "https://site.example/news/story" in known  # same page, query dropped
    assert "https://site.example/news/other" not in known


def test_drop_unknown_keeps_real_citations_and_takes_out_the_rest():
    known = citations.Known(["https://real.example/a"])
    text = "Sales grew 12% [1](https://real.example/a) and costs fell [2](https://invented.example/b). See [docs](https://x.example)."
    cleaned, removed = citations.drop_unknown(text, known)
    assert cleaned == "Sales grew 12% [1](https://real.example/a) and costs fell. See [docs](https://x.example)."
    assert removed == ["https://invented.example/b"]


def test_links_the_person_gave_and_tool_results_count():
    agent = {"messages": [{"role": "user", "content": "Summarise https://their.example/page"},
                          {"role": "assistant", "content": [{"type": "text", "text": "see https://assistant.example"}]},
                          {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1",
                                                        "content": '{"url": "https://found.example/x"}'}]}],
             "transcript": [{"type": "tool", "tool": "run_helpers", "helpers": [{"answer": "per https://helper.example/r"}]}]}
    known = citations.known_in_conversation(agent)
    for url in ("https://their.example/page", "https://found.example/x", "https://helper.example/r"):
        assert url in known
    assert "https://assistant.example" not in known  # Saker's own earlier words don't make a link real


def test_answers_lose_citations_to_pages_the_task_never_got(client, monkeypatch):
    from billing_support import grant_paid_code

    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "Research", "description": ""}).json()
    monkeypatch.setattr(agent_loop, "search_web", lambda q, **o: [
        {"title": "Market report", "url": "https://report.example/2026", "content": "The market grew 12% in 2026."}])
    answer = ("The market grew 12% in 2026 [1](https://report.example/2026), led by exports "
              "[2](https://never-seen.example/exports).")
    model = FakeModel([[_tool("web_search", {"query": "market growth 2026"}, "s")], [{"type": "text", "text": answer}]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "How fast did the market grow?",
                                                         "engine": "agent"})
    assert job.status_code in {200, 201, 202}, job.text
    done = client.post(f"/work/jobs/{job.json()['id']}/run", headers=headers).json()
    assert done["status"] == "completed", done.get("error")
    from app.database import SessionLocal
    from app.models import WorkJob

    with SessionLocal() as db:
        row = db.get(WorkJob, job.json()["id"])
        texts = agent_loop.latest_answer(agent_loop.state(row))
        assert row.result_json["answer"] == texts
    assert "[1](https://report.example/2026)" in texts
    assert "never-seen.example" not in texts and "led by exports." in texts
