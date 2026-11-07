from datetime import datetime, timezone

from app.intelligence.classification import classify_task
from app.services import map_context
from app.services.capability_selection import select_capabilities


class Provider:
    def search(self, query):
        points = {"Lahore": (74.3587, 31.5204), "Islamabad": (73.0479, 33.6844)}
        longitude, latitude = points[query]
        return {"provider": "fixture-map", "retrieved_at": datetime.now(timezone.utc), "temporary": True,
                "places": [{"name": query, "address": query, "longitude": longitude, "latitude": latitude}]}

    def route(self, coordinates, mode):
        return {"provider": "fixture-map", "retrieved_at": datetime.now(timezone.utc), "mode": mode,
                "routes": [{"distance_m": 375000, "duration_s": 16200, "geometry": {"type": "LineString", "coordinates": coordinates}}]}


def test_route_request_uses_geocoded_provider_evidence(monkeypatch):
    monkeypatch.setattr(map_context, "configured_provider", Provider)
    result = map_context.resolve_map_context("Give me directions from Lahore to Islamabad")
    assert result["status"] == "available" and result["provider"] == "fixture-map"
    assert result["origin"]["name"] == "Lahore" and result["destination"]["name"] == "Islamabad"
    assert result["routes"][0]["distance_m"] == 375000
    assert "geometry" not in result["routes"][0]
    assert "traffic" in result["limitations"]


def test_unconfigured_maps_is_explicit_and_never_fabricates(monkeypatch):
    def unavailable():
        raise map_context.MapUnavailable("secret detail")
    monkeypatch.setattr(map_context, "configured_provider", unavailable)
    result = map_context.resolve_map_context("Where is Lahore?")
    assert result == {"status": "unavailable", "intent": {"kind": "lookup", "query": "Lahore"},
                      "reason": "Map provider is not configured."}
    assert "secret" not in str(result)


def test_map_intent_enters_structured_capability_selection():
    goal = "Give me directions from Lahore to Islamabad"
    selected = select_capabilities(goal, classify_task(goal), enabled_skills=[], connected_connectors=[])
    assert "maps" in selected["required_tools"]
    assert selected["needs_current_research"] is True


def test_travel_mode_is_preserved():
    assert map_context.map_intent("Walk from Lahore to Islamabad")["mode"] == "walking"
    assert map_context.map_intent("Cycle from Lahore to Islamabad")["mode"] == "cycling"
    assert map_context.map_intent("Directions from Lahore to Islamabad")["mode"] == "driving"
    assert map_context.map_intent("How do I get from Lahore to Islamabad?")["mode"] == "driving"
    assert map_context.map_intent("Walking directions from Lahore to Islamabad")["mode"] == "walking"
    assert map_context.map_intent("Cycling route from Lahore to Islamabad")["mode"] == "cycling"


def test_place_discovery_uses_maps_without_capturing_general_questions():
    assert map_context.map_intent("Find hotels in Lahore") == {
        "kind": "lookup", "query": "Find hotels in Lahore",
    }
    assert map_context.map_intent("Nearest pharmacy to Gulberg Lahore?") == {
        "kind": "lookup", "query": "Nearest pharmacy to Gulberg Lahore",
    }
    assert map_context.map_intent("Find the latest AI research") is None


def test_non_map_question_does_not_call_provider(monkeypatch):
    monkeypatch.setattr(map_context, "configured_provider", lambda: (_ for _ in ()).throw(AssertionError("called")))
    assert map_context.resolve_map_context("Explain photosynthesis") is None


def test_chat_preparation_attaches_map_evidence_and_honors_no_web(registered_user, db_session, monkeypatch):
    from dataclasses import dataclass
    from types import SimpleNamespace

    from app.services import chat_service

    for name, value in {
        "save_message": lambda **kwargs: None,
        "load_chat_history": lambda **kwargs: [],
        "search_memories": lambda *args: [],
        "search_documents": lambda *args: [],
        "create_plan": lambda *args: {},
    }.items():
        monkeypatch.setattr(chat_service, name, value)
    calls = []
    monkeypatch.setattr(chat_service, "resolve_map_context", lambda goal: calls.append(goal) or {
        "status": "available", "provider": "fixture-map", "routes": [{"distance_m": 1, "duration_s": 2}],
    })
    captured = {}

    @dataclass(frozen=True)
    class Prepared:
        prompt: str

    def prepare(message, **kwargs):
        captured.clear()
        captured.update(kwargs)
        return Prepared(prompt="prepared")

    monkeypatch.setattr(chat_service.falcon_own_module, "prepare", prepare)

    def request(message):
        return SimpleNamespace(chat_id=999999, message=message, incognito=False, mode="chat", provider=None,
                               model=None, web_enabled=False, actions=[], finance_symbol=None, news_story_id=None)

    chat_service._prepare_chat_context(request("Directions from Lahore to Islamabad"), registered_user["username"], db_session)
    assert calls == ["Directions from Lahore to Islamabad"]
    assert captured["extra"]["maps_context"]["provider"] == "fixture-map"

    chat_service._prepare_chat_context(request("Where is Lahore without searching the web?"), registered_user["username"], db_session)
    assert calls == ["Directions from Lahore to Islamabad"]
    assert captured["extra"]["maps_context"] is None
