"""Phone actions: alarms, timers, calendar events, calls and maps as cards the person taps (the Android app opens them)."""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest
from auth_support import _auth
from test_agent_loop import FakeModel, _start, _text, _tool

from app.services import agent_loop, phone_actions


def test_alarm_timer_call_and_map_cards():
    alarm = phone_actions.build({"action": "alarm", "time": "6:45", "label": "Gym", "days": ["mon", "Friday"]}, None)
    q = parse_qs(urlparse(alarm["link"]).query)
    assert alarm["link"].startswith("saker-phone://alarm?") and q == {"hour": ["6"], "minute": ["45"], "label": ["Gym"], "days": ["2,6"]}
    assert alarm["summary"] == "Alarm at 06:45, repeats Mon, Fri"
    timer = phone_actions.build({"action": "timer", "minutes": 90, "label": "Bread"}, None)
    assert parse_qs(urlparse(timer["link"]).query)["seconds"] == ["5400"] and timer["summary"] == "Timer for 1 h 30 min"
    call = phone_actions.build({"action": "call", "phone": "+92 (300) 123-4567"}, None)
    assert call["tel"] == "+923001234567"
    place = phone_actions.build({"action": "map", "place": "Peshawar Museum"}, None)
    assert "Peshawar+Museum" in place["link"] and place["web"].startswith("https://www.google.com/maps/")
    for bad in ({"action": "alarm", "time": "25:00"}, {"action": "timer", "minutes": 0}, {"action": "call", "phone": "12"},
                {"action": "calendar_event", "time": "tomorrow"}, {"action": "fly"}):
        with pytest.raises(ValueError):
            phone_actions.build(bad, None)


def test_calendar_events_use_the_persons_time_zone_and_come_with_an_ics_file():
    card = phone_actions.build({"action": "calendar_event", "label": "Dentist, Dr. Khan", "time": "2026-12-14T15:30",
                                "minutes": 45, "location": "Saddar, Karachi"}, "Asia/Karachi")
    q = parse_qs(urlparse(card["link"]).query)
    assert int(q["start"][0]) == 1797244200000  # 15:30 in Karachi = 10:30 UTC
    assert int(q["end"][0]) - int(q["start"][0]) == 45 * 60 * 1000
    assert card["summary"].startswith("Mon 14 Dec, 15:30 · 45 min")
    assert "DTSTART:20261214T103000Z" in card["ics"] and "SUMMARY:Dentist\\, Dr. Khan" in card["ics"] and "BEGIN:VALARM" in card["ics"]


def test_saker_shows_the_card_in_the_task_on_any_plan(client, monkeypatch):
    _, headers = _auth(client)
    model = FakeModel([
        [_tool("phone_action", {"action": "alarm", "time": "07:00", "label": "Wake up"}, "p1")],
        [_text("Tap the card to set it.")],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = _start(client, headers, "Wake me at 7")
    assert job["status"] == "completed", job.get("error")
    cards = [e for e in job["agent"]["transcript"] if e["type"] == "phone_action"]
    assert len(cards) == 1 and cards[0]["link"] == "saker-phone://alarm?hour=7&minute=0&label=Wake+up" and cards[0]["button"] == "Set alarm"


def test_ics_text_escapes_semicolons_commas_and_new_lines():
    assert phone_actions._ics_text("Lunch; then gym, maybe\nlater \\ ok") == "Lunch\\; then gym\\, maybe\\nlater \\\\ ok"


def test_phone_actions_compiles_without_escape_warnings():
    """An invalid escape like "\\;" is a SyntaxWarning now and will become an error in a later Python."""
    import warnings
    from pathlib import Path

    source = Path(phone_actions.__file__).read_text()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        compile(source, phone_actions.__file__, "exec")
