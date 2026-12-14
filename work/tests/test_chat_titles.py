from types import SimpleNamespace

from app.services import agent_loop


def _job(goal, title=None, plan=None):
    return SimpleNamespace(goal=goal, title=title if title is not None else goal.splitlines()[0][:160], plan_json=plan or {})


def _agent(answer):
    return {"transcript": [{"type": "user", "text": "q"}, {"type": "text", "text": answer}]}


def test_first_answer_gives_the_chat_a_short_topic_title(monkeypatch):
    monkeypatch.setattr(agent_loop, "_TITLES_IN_TESTS", True)
    monkeypatch.setattr(agent_loop, "call_model", lambda **_: {"content": [{"type": "text", "text": "\"Faster bakery website.\""}]})
    job = _job("Give me 5 tips to make a small bakery website load faster.")
    agent_loop._auto_title(job, _agent("1. Shrink photos..."))
    assert job.title == "Faster bakery website"


def test_a_title_the_person_set_and_greetings_are_left_alone(monkeypatch):
    monkeypatch.setattr(agent_loop, "_TITLES_IN_TESTS", True)
    monkeypatch.setattr(agent_loop, "call_model", lambda **_: {"content": [{"type": "text", "text": "Greeting"}]})
    greeting = _job("hi")
    agent_loop._auto_title(greeting, _agent("Hi! What can I help with?"))
    assert greeting.title == "hi"
    named = _job("Plan my week", title="My week")
    monkeypatch.setattr(agent_loop, "call_model", lambda **_: {"content": [{"type": "text", "text": "Weekly plan"}]})
    agent_loop._auto_title(named, _agent("Here is a plan"))
    assert named.title == "My week"
