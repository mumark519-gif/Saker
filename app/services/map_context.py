"""Deterministic, provider-backed map context for ordinary Chat requests."""
from __future__ import annotations

import re
from typing import Any

from app.services.maps_service import MapProviderError, MapUnavailable, configured_provider

_ROUTE = re.compile(
    r"\b((?:(?:walking|cycling|driving)\s+)?(?:directions?|route|travel time)|drive|walk|cycle|how (?:do|can) i get)\s+from\s+(.{2,120}?)\s+to\s+(.{2,120}?)(?:[?.!]|$)",
    re.IGNORECASE,
)
_LOOKUP = re.compile(
    r"^(?:where is|locate|find the address of|map of|coordinates for|show me)\s+(.{2,120}?)(?:[?.!]|$)",
    re.IGNORECASE,
)
_DISCOVERY = re.compile(
    r"^(?:(?:find|show me|search for)\s+)?(?:the\s+)?(?:nearest|nearby|best|top)?\s*"
    r"(?:hotels?|restaurants?|cafes?|coffee shops?|pharmacy|pharmacies|hospitals?|airports?|banks?|atms?|"
    r"gas stations?|petrol stations?|stores?|shops?|businesses|places to (?:eat|stay|visit))\b.{0,120}$",
    re.IGNORECASE,
)


def _route_mode(action: str) -> str:
    normalized = action.casefold()
    if "walk" in normalized:
        return "walking"
    if "cycl" in normalized:
        return "cycling"
    return "driving"


def map_intent(goal: str) -> dict[str, str] | None:
    text = " ".join(str(goal or "").split())
    route = _ROUTE.search(text)
    if route:
        return {
            "kind": "route",
            "origin": route.group(2).strip(),
            "destination": route.group(3).strip(),
            "mode": _route_mode(route.group(1)),
        }
    lookup = _LOOKUP.search(text)
    if lookup:
        return {"kind": "lookup", "query": lookup.group(1).strip()}
    if _DISCOVERY.match(text):
        return {"kind": "lookup", "query": text.rstrip("?.!")}
    return None


def _first_place(response: dict[str, Any], label: str) -> dict[str, Any]:
    places = response.get("places")
    if not isinstance(places, list) or not places:
        raise MapProviderError(f"Map provider returned no usable {label} match")
    place = places[0]
    if not isinstance(place, dict):
        raise MapProviderError(f"Map provider returned an invalid {label} match")
    return place


def resolve_map_context(goal: str) -> dict[str, Any] | None:
    intent = map_intent(goal)
    if intent is None:
        return None
    try:
        provider = configured_provider()
        if intent["kind"] == "lookup":
            response = provider.search(intent["query"])
            return {
                "status": "available",
                "intent": intent,
                "provider": response.get("provider"),
                "retrieved_at": response.get("retrieved_at"),
                "temporary": response.get("temporary") is True,
                "places": response.get("places", []),
                "limitations": "Geocoding result; business hours, availability and live conditions are not verified.",
            }
        origin_response = provider.search(intent["origin"])
        destination_response = provider.search(intent["destination"])
        origin = _first_place(origin_response, "origin")
        destination = _first_place(destination_response, "destination")
        route = provider.route(
            [
                (float(origin["longitude"]), float(origin["latitude"])),
                (float(destination["longitude"]), float(destination["latitude"])),
            ],
            intent["mode"],
        )
        bounded_routes = []
        for item in route.get("routes", [])[:3]:
            if isinstance(item, dict):
                bounded_routes.append({key: item[key] for key in ("distance_m", "duration_s") if key in item})
        return {
            "status": "available",
            "intent": intent,
            "provider": route.get("provider"),
            "retrieved_at": route.get("retrieved_at"),
            "mode": route.get("mode"),
            "origin": origin,
            "destination": destination,
            "routes": bounded_routes,
            "limitations": "Provider road estimate retrieved now; traffic, future conditions and opening hours are not verified.",
        }
    except MapUnavailable:
        return {"status": "unavailable", "intent": intent, "reason": "Map provider is not configured."}
    except (MapProviderError, ValueError, KeyError, TypeError, OverflowError):
        return {"status": "unavailable", "intent": intent, "reason": "Map provider could not return a usable result."}
