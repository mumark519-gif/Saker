"""Validate and bound user-owned GeoJSON layers before persistence."""

from __future__ import annotations

import json
import math

MAX_LAYER_BYTES = 300_000
MAX_FEATURES = 200
MAX_POINTS = 10_000


def validate_layer(value: object) -> tuple[dict, list[float]]:
    if not isinstance(value, dict) or value.get("type") != "FeatureCollection" or "crs" in value:
        raise ValueError("Layer must be a WGS84 GeoJSON FeatureCollection")
    try:
        if len(json.dumps(value, allow_nan=False, separators=(",", ":")).encode("utf-8")) > MAX_LAYER_BYTES:
            raise ValueError("GeoJSON layer exceeds the 300 KB limit")
    except (TypeError, OverflowError) as exc:
        raise ValueError("GeoJSON layer contains unsupported values") from exc
    features = value.get("features")
    if not isinstance(features, list) or not 1 <= len(features) <= MAX_FEATURES:
        raise ValueError("GeoJSON layer needs 1–200 features")
    total_points = 0
    west, south, east, north = 180.0, 90.0, -180.0, -90.0

    def point(raw: object) -> list[float]:
        nonlocal total_points, west, south, east, north
        if not isinstance(raw, list) or len(raw) != 2 or any(isinstance(part, bool) for part in raw):
            raise ValueError("GeoJSON positions must be longitude/latitude pairs")
        try:
            lon, lat = float(raw[0]), float(raw[1])
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("GeoJSON positions must be numeric") from exc
        if not math.isfinite(lon) or not math.isfinite(lat) or not -180 <= lon <= 180 or not -90 <= lat <= 90:
            raise ValueError("GeoJSON position is outside longitude/latitude bounds")
        total_points += 1
        if total_points > MAX_POINTS:
            raise ValueError("GeoJSON layer exceeds the 10,000-position limit")
        west, south, east, north = min(west, lon), min(south, lat), max(east, lon), max(north, lat)
        return [lon, lat]

    clean_features = []
    for feature in features:
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise ValueError("GeoJSON layer contains an invalid feature")
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict):
            raise ValueError("GeoJSON feature needs geometry")
        kind = geometry.get("type")
        coordinates = geometry.get("coordinates")
        if kind == "Point":
            clean_coordinates = point(coordinates)
        elif kind == "LineString":
            if not isinstance(coordinates, list) or not 2 <= len(coordinates) <= 2_000:
                raise ValueError("GeoJSON line needs 2–2,000 positions")
            clean_coordinates = [point(raw) for raw in coordinates]
        elif kind == "Polygon":
            if not isinstance(coordinates, list) or not 1 <= len(coordinates) <= 5:
                raise ValueError("GeoJSON polygon needs 1–5 rings")
            clean_coordinates = []
            count = 0
            for ring in coordinates:
                if not isinstance(ring, list) or len(ring) < 4:
                    raise ValueError("GeoJSON polygon ring needs at least four positions")
                count += len(ring)
                if count > 2_000:
                    raise ValueError("GeoJSON polygon exceeds 2,000 positions")
                clean_ring = [point(raw) for raw in ring]
                if clean_ring[0] != clean_ring[-1]:
                    raise ValueError("GeoJSON polygon rings must be closed")
                clean_coordinates.append(clean_ring)
        else:
            raise ValueError("Only Point, LineString, and Polygon geometries are supported")
        props = feature.get("properties") or {}
        if not isinstance(props, dict) or len(props) > 20:
            raise ValueError("GeoJSON feature has too many properties")
        clean_props = {}
        for key, item in props.items():
            if not isinstance(key, str) or not 1 <= len(key) <= 80:
                raise ValueError("GeoJSON property name is invalid")
            if isinstance(item, str):
                if len(item) > 500:
                    raise ValueError("GeoJSON property value is too long")
            elif item is not None and not isinstance(item, (bool, int, float)):
                raise ValueError("GeoJSON property value must be scalar")
            elif isinstance(item, float) and not math.isfinite(item):
                raise ValueError("GeoJSON property value must be finite")
            clean_props[key] = item
        clean_features.append({"type": "Feature", "geometry": {"type": kind, "coordinates": clean_coordinates},
                               "properties": clean_props})
    return {"type": "FeatureCollection", "features": clean_features}, [west, south, east, north]


def _distance_m(a: list[float], b: list[float]) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    dlon = (lon2 - lon1 + math.pi) % (2 * math.pi) - math.pi
    dlat = lat2 - lat1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6_371_008.8 * 2 * math.asin(min(1.0, math.sqrt(h)))


def _ring_relation(point: list[float], ring: list[list[float]]) -> int:
    """0 outside, 1 inside, 2 on boundary; unwrap longitude across the antimeridian."""
    unwrapped = [ring[0][:]]
    for lon, lat in ring[1:]:
        previous = unwrapped[-1][0]
        unwrapped.append([previous + (lon - previous + 180) % 360 - 180, lat])
    # Shift the query near the ring, preserving antimeridian-crossing shapes.
    center = sum(vertex[0] for vertex in unwrapped[:-1]) / (len(unwrapped) - 1)
    x = point[0] + 360 * round((center - point[0]) / 360)
    y = point[1]
    inside = False
    for (ax, ay), (bx, by) in zip(unwrapped, unwrapped[1:]):
        cross = (x - ax) * (by - ay) - (y - ay) * (bx - ax)
        if abs(cross) <= 1e-10 and min(ax, bx) - 1e-10 <= x <= max(ax, bx) + 1e-10 \
                and min(ay, by) - 1e-10 <= y <= max(ay, by) + 1e-10:
            return 2
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return 1 if inside else 0


def query_layer(value: dict, longitude: float, latitude: float, radius_m: float) -> dict:
    """Query every feature: nearby Points and containing Polygons; LineStrings are not evaluated."""
    query = [longitude, latitude]
    matches = []
    unsupported = 0
    for index, feature in enumerate(value["features"]):
        geometry = feature["geometry"]
        kind = geometry["type"]
        coordinates = geometry["coordinates"]
        if kind == "Point":
            distance = _distance_m(query, coordinates)
            if distance <= radius_m:
                matches.append({"feature_index": index, "geometry_type": kind,
                                "match": "within_radius", "distance_m": round(distance, 2),
                                "properties": feature["properties"]})
        elif kind == "Polygon":
            outer = _ring_relation(query, coordinates[0])
            if outer and all(_ring_relation(query, hole) == 0 for hole in coordinates[1:]):
                matches.append({"feature_index": index, "geometry_type": kind,
                                "match": "inside_polygon", "distance_m": None,
                                "properties": feature["properties"]})
        else:
            unsupported += 1
    matches.sort(key=lambda item: (item["distance_m"] is None,
                                   item["distance_m"] if item["distance_m"] is not None else 0,
                                   item["feature_index"]))
    return {"query": {"longitude": longitude, "latitude": latitude, "radius_m": radius_m},
            "evaluated_features": len(value["features"]), "unsupported_line_features": unsupported,
            "matches": matches, "source": "user_upload", "method": "great_circle_point_distance_and_planar_polygon_containment"}
