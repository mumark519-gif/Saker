"""Bounded, server-side Mapbox geocoding and routing adapter.

Search results use Mapbox's temporary geocoding mode and must not be persisted.
No provider key is ever returned to a browser client.
"""

from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from typing import Protocol

import requests

BASE_URL = "https://api.mapbox.com"
MAX_RESPONSE_BYTES = 1_000_000


class MapUnavailable(RuntimeError):
    pass


class MapProviderError(RuntimeError):
    pass


class MapProvider(Protocol):
    def search(self, query: str) -> dict: ...
    def route(self, coordinates: list[tuple[float, float]], mode: str) -> dict: ...
    def optimize(self, coordinates: list[tuple[float, float]], mode: str) -> dict: ...
    def matrix(self, coordinates: list[tuple[float, float]], mode: str) -> dict: ...


def _valid_point(longitude: float, latitude: float) -> bool:
    return math.isfinite(longitude) and math.isfinite(latitude) and -180 <= longitude <= 180 and -90 <= latitude <= 90


class MapboxProvider:
    def __init__(self, access_token: str):
        if not access_token.strip():
            raise MapUnavailable("Map provider is not configured")
        self._access_token = access_token.strip()

    def _get(self, path: str, params: dict) -> dict:
        # Only literal paths supplied by this adapter reach the fixed Mapbox host.
        try:
            response = requests.get(
                f"{BASE_URL}{path}", params={**params, "access_token": self._access_token},
                timeout=12, stream=True, allow_redirects=False,
                headers={"Accept": "application/json", "User-Agent": "FalconMaps/1.0"},
            )
            try:
                if response.status_code != 200:
                    raise MapProviderError("Map provider request failed")
                chunks = []
                size = 0
                for chunk in response.iter_content(65_536):
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise MapProviderError("Map provider response was too large")
                    chunks.append(chunk)
                import json
                data = json.loads(b"".join(chunks))
                if not isinstance(data, dict):
                    raise MapProviderError("Map provider response was invalid")
                return data
            finally:
                response.close()
        except (requests.RequestException, ValueError) as exc:
            raise MapProviderError("Map provider is temporarily unavailable") from exc

    def search(self, query: str) -> dict:
        text = " ".join(query.split())
        if len(text) < 2 or len(text) > 120 or len(text.split()) > 20 or ";" in text:
            raise ValueError("Search must contain 2–120 characters and at most 20 words")
        data = self._get("/search/geocode/v6/forward", {"q": text, "limit": 5, "autocomplete": "false"})
        features = data.get("features")
        if not isinstance(features, list):
            raise MapProviderError("Map provider response was invalid")
        results = []
        for feature in features[:5]:
            if not isinstance(feature, dict):
                continue
            geometry = feature.get("geometry") or {}
            point = geometry.get("coordinates") if isinstance(geometry, dict) else None
            props = feature.get("properties") or {}
            if not isinstance(point, list) or len(point) != 2 or not isinstance(props, dict):
                continue
            try:
                lon, lat = float(point[0]), float(point[1])
            except (TypeError, ValueError):
                continue
            if not _valid_point(lon, lat):
                continue
            name = str(props.get("name") or "")[:200]
            if not name:
                continue
            results.append({
                "id": str(props.get("mapbox_id") or feature.get("id") or "")[:256],
                "name": name, "address": str(props.get("full_address") or props.get("place_formatted") or name)[:400],
                "longitude": lon, "latitude": lat, "feature_type": str(props.get("feature_type") or "")[:80],
                "provider": "mapbox", "temporary": True,
            })
        return {"query": text, "places": results, "provider": "mapbox",
                "retrieved_at": datetime.now(timezone.utc), "temporary": True}

    @staticmethod
    def _route_items(items: list) -> list[dict]:
        routes = []
        for item in items[:3]:
            if not isinstance(item, dict):
                continue
            geometry = item.get("geometry") or {}
            points = geometry.get("coordinates") if isinstance(geometry, dict) else None
            try:
                distance = float(item["distance"])
                duration = float(item["duration"])
            except (KeyError, TypeError, ValueError):
                continue
            if not math.isfinite(distance) or not math.isfinite(duration) or min(distance, duration) < 0:
                continue
            if not isinstance(points, list) or len(points) < 2 or len(points) > 20_000:
                continue
            clean = []
            for point in points:
                if not isinstance(point, list) or len(point) != 2:
                    clean = []
                    break
                try:
                    lon, lat = float(point[0]), float(point[1])
                except (TypeError, ValueError):
                    clean = []
                    break
                if not _valid_point(lon, lat):
                    clean = []
                    break
                clean.append([lon, lat])
            if clean:
                route = {"distance_m": distance, "duration_s": duration,
                         "geometry": {"type": "LineString", "coordinates": clean}}
                raw_legs = item.get("legs")
                if isinstance(raw_legs, list):
                    legs = []
                    for raw_leg in raw_legs:
                        if not isinstance(raw_leg, dict):
                            legs = []
                            break
                        try:
                            leg_distance = float(raw_leg["distance"])
                            leg_duration = float(raw_leg["duration"])
                        except (KeyError, TypeError, ValueError, OverflowError):
                            legs = []
                            break
                        if not math.isfinite(leg_distance) or not math.isfinite(leg_duration) or min(leg_distance, leg_duration) < 0:
                            legs = []
                            break
                        legs.append({"distance_m": leg_distance, "duration_s": leg_duration})
                    if len(legs) == len(raw_legs) and legs:
                        route["legs"] = legs
                routes.append(route)
        if not routes:
            raise MapProviderError("Map provider returned no usable route")
        return routes

    @staticmethod
    def _positions(coordinates: list[tuple[float, float]], mode: str, minimum: int) -> tuple[str, str]:
        profiles = {"driving": "mapbox/driving", "walking": "mapbox/walking", "cycling": "mapbox/cycling"}
        if mode not in profiles or not minimum <= len(coordinates) <= 12 or not all(
            _valid_point(lon, lat) for lon, lat in coordinates
        ):
            raise ValueError(f"Route needs {minimum}–12 valid points and a supported travel mode")
        positions = ";".join(f"{lon:.6f},{lat:.6f}" for lon, lat in coordinates)
        return profiles[mode], positions

    def route(self, coordinates: list[tuple[float, float]], mode: str) -> dict:
        profile, positions = self._positions(coordinates, mode, 2)
        data = self._get(f"/directions/v5/{profile}/{positions}",
                         {"geometries": "geojson", "overview": "full", "alternatives": "true"})
        if data.get("code") != "Ok" or not isinstance(data.get("routes"), list):
            raise MapProviderError("No route was returned by the map provider")
        return {"routes": self._route_items(data["routes"]), "mode": mode, "provider": "mapbox",
                "retrieved_at": datetime.now(timezone.utc)}

    def optimize(self, coordinates: list[tuple[float, float]], mode: str) -> dict:
        profile, positions = self._positions(coordinates, mode, 3)
        data = self._get(f"/optimized-trips/v1/{profile}/{positions}", {
            "geometries": "geojson", "overview": "full", "roundtrip": "false",
            "source": "first", "destination": "last",
        })
        if data.get("code") != "Ok" or not isinstance(data.get("trips"), list) or not isinstance(data.get("waypoints"), list):
            raise MapProviderError("No optimized route was returned by the map provider")
        waypoints = data["waypoints"]
        if len(waypoints) != len(coordinates):
            raise MapProviderError("Map provider returned an invalid stop order")
        positions_by_input = []
        for item in waypoints:
            index = item.get("waypoint_index") if isinstance(item, dict) else None
            if type(index) is not int or index < 0 or index >= len(coordinates):
                raise MapProviderError("Map provider returned an invalid stop order")
            positions_by_input.append(index)
        if sorted(positions_by_input) != list(range(len(coordinates))) or positions_by_input[0] != 0 or positions_by_input[-1] != len(coordinates) - 1:
            raise MapProviderError("Map provider returned an invalid stop order")
        order = sorted(range(len(coordinates)), key=lambda input_index: positions_by_input[input_index])
        route = self._route_items(data["trips"])[0]
        return {"order": order, "route": route, "mode": mode, "provider": "mapbox",
                "retrieved_at": datetime.now(timezone.utc),
                "constraint_note": "Fixed start and finish; intermediate stops optimized for provider route weight. Opening hours and appointments are not considered."}

    def matrix(self, coordinates: list[tuple[float, float]], mode: str) -> dict:
        profile, positions = self._positions(coordinates, mode, 2)
        if len(coordinates) > 6:
            raise ValueError("Matrix supports at most six points per request")
        data = self._get(f"/directions-matrix/v1/{profile}/{positions}",
                         {"annotations": "duration,distance"})
        if data.get("code") != "Ok":
            raise MapProviderError("No travel matrix was returned by the map provider")
        size = len(coordinates)
        matrices = []
        for field in ("durations", "distances"):
            raw = data.get(field)
            if not isinstance(raw, list) or len(raw) != size:
                raise MapProviderError("Map provider returned an invalid travel matrix")
            clean = []
            for row in raw:
                if not isinstance(row, list) or len(row) != size:
                    raise MapProviderError("Map provider returned an invalid travel matrix")
                cells = []
                for value in row:
                    if value is None:
                        cells.append(None)
                        continue
                    if isinstance(value, bool):
                        raise MapProviderError("Map provider returned an invalid travel matrix")
                    try:
                        number = float(value)
                    except (TypeError, ValueError) as exc:
                        raise MapProviderError("Map provider returned an invalid travel matrix") from exc
                    if not math.isfinite(number) or number < 0:
                        raise MapProviderError("Map provider returned an invalid travel matrix")
                    cells.append(number)
                clean.append(cells)
            matrices.append(clean)
        return {"durations_s": matrices[0], "distances_m": matrices[1],
                "mode": mode, "provider": "mapbox", "retrieved_at": datetime.now(timezone.utc),
                "element_count": size * size,
                "note": "Directional provider road-network estimates; null means no route. No straight-line fallback or schedule constraint was used."}


def configured_provider() -> MapProvider:
    return MapboxProvider(os.getenv("FALCON_MAPBOX_ACCESS_TOKEN", ""))
