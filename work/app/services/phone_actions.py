"""Things Saker does on the person's phone, like Claude's phone app: set an alarm or a timer, add a calendar event,
call a number, open a place in Maps.

Saker proposes the action as a card in the task; the person taps it. In the Android app the card opens a
saker-phone:// link that the app hands to the phone's own Clock, Calendar, Phone or Maps app (no extra permissions,
and nothing happens without that tap). Elsewhere, calendar events come as an .ics file any calendar can open.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

SPEC = {
    "name": "phone_action",
    "description": (
        "Do something on the person's phone, like a phone assistant: set an alarm, start a timer, add a calendar event "
        "(also for reminders at a time), call a number or open a place in Maps. It shows a card they tap to do it "
        "(in the Saker Android app it opens their Clock, Calendar, Phone or Maps; on a computer calendar events "
        "download for any calendar). Times are in the person's time zone. Use it when they ask for any of these, "
        "instead of only telling them how."),
    "input_schema": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["alarm", "timer", "calendar_event", "call", "map"]},
        "label": {"type": "string", "description": "Alarm or timer label, or the event title"},
        "time": {"type": "string", "description": "alarm: HH:MM (24-hour). calendar_event: start, YYYY-MM-DDTHH:MM local time"},
        "minutes": {"type": "integer", "description": "timer length, or calendar_event length (default 60)"},
        "location": {"type": "string"}, "notes": {"type": "string"},
        "phone": {"type": "string", "description": "call: the number"},
        "place": {"type": "string", "description": "map: an address or a place name"},
        "days": {"type": "array", "items": {"type": "string"}, "description": "alarm: repeat on these days, e.g. [\"mon\",\"fri\"]"},
    }, "required": ["action"], "additionalProperties": False},
}

DAYS = {"sun": 1, "mon": 2, "tue": 3, "wed": 4, "thu": 5, "fri": 6, "sat": 7}  # java.util.Calendar numbering


def _zone(name: str | None):
    try:
        return ZoneInfo(name) if name else timezone.utc
    except Exception:  # noqa: BLE001
        return timezone.utc


def build(args: dict[str, Any], time_zone: str | None) -> dict[str, Any]:
    """Check the request and make the card: a title, a one-line summary, the phone link and (events) .ics text."""
    action = str(args.get("action") or "")
    label = str(args.get("label") or "").strip()[:120]
    if action == "alarm":
        found = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(args.get("time") or ""))
        if not found or int(found.group(1)) > 23 or int(found.group(2)) > 59:
            raise ValueError("Give the alarm time as HH:MM, 24-hour, like 06:45.")
        hour, minute = int(found.group(1)), int(found.group(2))
        days = [DAYS[d[:3].lower()] for d in args.get("days") or [] if d[:3].lower() in DAYS]
        query = {"hour": hour, "minute": minute, "label": label, **({"days": ",".join(map(str, sorted(set(days))))} if days else {})}
        repeat = f", repeats {', '.join(d[:3].title() for d in args.get('days') or [] if d[:3].lower() in DAYS)}" if days else ""
        return {"action": action, "title": label or "Alarm", "summary": f"Alarm at {hour:02d}:{minute:02d}{repeat}",
                "link": f"saker-phone://alarm?{urlencode(query)}", "button": "Set alarm"}
    if action == "timer":
        minutes = int(args.get("minutes") or 0)
        if not 0 < minutes <= 24 * 60:
            raise ValueError("Give the timer length in minutes (1 to 1440).")
        text = f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"
        return {"action": action, "title": label or "Timer", "summary": f"Timer for {text}",
                "link": f"saker-phone://timer?{urlencode({'seconds': minutes * 60, 'label': label})}", "button": "Start timer"}
    if action == "calendar_event":
        if not label:
            raise ValueError("Give the event a title (label).")
        try:
            start_local = datetime.fromisoformat(str(args.get("time") or "").strip())
        except ValueError as exc:
            raise ValueError("Give the start as YYYY-MM-DDTHH:MM in the person's local time.") from exc
        zone = _zone(time_zone)
        start = (start_local if start_local.tzinfo else start_local.replace(tzinfo=zone)).astimezone(timezone.utc)
        minutes = max(5, min(int(args.get("minutes") or 60), 24 * 60))
        end = start + timedelta(minutes=minutes)
        location, notes = str(args.get("location") or "")[:200], str(args.get("notes") or "")[:1000]
        query = {"title": label, "start": int(start.timestamp() * 1000), "end": int(end.timestamp() * 1000),
                 "location": location, "notes": notes}
        local = start.astimezone(zone)
        return {"action": action, "title": label, "summary": f"{local:%a %d %b, %H:%M} · {minutes} min"
                + (f" · {location}" if location else ""), "link": f"saker-phone://event?{urlencode(query)}",
                "button": "Add to calendar", "ics": ics(label, start, end, location, notes)}
    if action == "call":
        number = re.sub(r"[^\d+]", "", str(args.get("phone") or ""))
        if len(number.lstrip("+")) < 5:
            raise ValueError("Give the phone number to call.")
        return {"action": action, "title": label or number, "summary": f"Call {number}",
                "link": f"saker-phone://call?{urlencode({'number': number})}", "button": "Call", "tel": number}
    if action == "map":
        place = str(args.get("place") or "").strip()[:200]
        if not place:
            raise ValueError("Give the address or place to open.")
        return {"action": action, "title": label or place, "summary": place,
                "link": f"saker-phone://map?{urlencode({'q': place})}", "button": "Open in Maps",
                "web": f"https://www.google.com/maps/search/?{urlencode({'api': 1, 'query': place})}"}
    raise ValueError("Choose alarm, timer, calendar_event, call or map.")


def _ics_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics(title: str, start: datetime, end: datetime, location: str = "", notes: str = "") -> str:
    stamp = "%Y%m%dT%H%M%SZ"
    import uuid

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Saker//Saker//EN", "BEGIN:VEVENT",
             f"UID:{uuid.uuid4().hex}@saker.llc", f"DTSTAMP:{datetime.now(timezone.utc):{stamp}}",
             f"DTSTART:{start:{stamp}}", f"DTEND:{end:{stamp}}", f"SUMMARY:{_ics_text(title)}"]
    if location:
        lines.append(f"LOCATION:{_ics_text(location)}")
    if notes:
        lines.append(f"DESCRIPTION:{_ics_text(notes)}")
    lines += ["BEGIN:VALARM", "TRIGGER:-PT10M", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_text(title)}", "END:VALARM",
              "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"
