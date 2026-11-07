"""Contract tests for the real Maps provider boundary without external charges."""

from __future__ import annotations

import json

from test_finance_api import _auth
from test_work_core import _project

from app.services import maps_service


class _Response:
    status_code = 200

    def __init__(self, data):
        self.content = json.dumps(data).encode()

    def iter_content(self, _size):
        yield self.content

    def close(self):
        pass


def test_maps_missing_provider_fails_honestly(client, monkeypatch):
    monkeypatch.delenv("FALCON_MAPBOX_ACCESS_TOKEN", raising=False)
    _, headers = _auth(client)
    assert client.get("/maps/status", headers=headers).json()["configured"] is False
    assert client.get("/maps/places", headers=headers, params={"q": "Islamabad"}).status_code == 503
    assert client.post("/maps/routes", headers=headers, json={"points": [
        {"longitude": 73.05, "latitude": 33.69}, {"longitude": 73.1, "latitude": 33.7},
    ]}).status_code == 503
    assert client.get("/maps/status").status_code == 401
    assert client.post("/maps/optimize", headers=headers, json={"points": [
        {"longitude": 73.05, "latitude": 33.69}, {"longitude": 73.1, "latitude": 33.7},
        {"longitude": 73.2, "latitude": 33.8},
    ]}).status_code == 503
    assert client.post("/maps/matrix", headers=headers, json={"points": [
        {"longitude": 73.05, "latitude": 33.69}, {"longitude": 73.1, "latitude": 33.7},
    ]}).status_code == 503


def test_maps_search_and_route_return_provenance_without_exposing_token(client, monkeypatch):
    monkeypatch.setenv("FALCON_MAPBOX_ACCESS_TOKEN", "test-mapbox-token")
    calls = []

    def fake_get(url, *, params, **kwargs):
        calls.append((url, params, kwargs))
        assert url.startswith("https://api.mapbox.com/")
        assert params["access_token"] == "test-mapbox-token"
        assert kwargs["allow_redirects"] is False
        if "/search/geocode/" in url:
            return _Response({"features": [{"id": "place-1", "geometry": {"coordinates": [73.05, 33.69]},
                "properties": {"name": "Islamabad", "full_address": "Islamabad, Pakistan", "feature_type": "place"}}]})
        return _Response({"code": "Ok", "routes": [{"distance": 1200, "duration": 240,
            "geometry": {"coordinates": [[73.05, 33.69], [73.1, 33.7]]}}]})

    monkeypatch.setattr(maps_service.requests, "get", fake_get)
    _, headers = _auth(client)
    status = client.get("/maps/status", headers=headers)
    assert status.status_code == 200 and status.json()["configured"] is True
    search = client.get("/maps/places", headers=headers, params={"q": "Islamabad"})
    assert search.status_code == 200, search.text
    assert search.json()["places"][0]["provider"] == "mapbox"
    assert search.json()["places"][0]["temporary"] is True
    assert "test-mapbox-token" not in search.text
    route = client.post("/maps/routes", headers=headers, json={"points": [
        {"longitude": 73.05, "latitude": 33.69}, {"longitude": 73.1, "latitude": 33.7},
    ], "mode": "driving"})
    assert route.status_code == 200, route.text
    assert route.json()["routes"][0]["distance_m"] == 1200
    assert route.json()["routes"][0]["geometry"]["type"] == "LineString"
    assert "test-mapbox-token" not in route.text
    assert len(calls) == 2


def test_maps_route_validation_and_provider_malformed_data(client, monkeypatch):
    monkeypatch.setenv("FALCON_MAPBOX_ACCESS_TOKEN", "test-mapbox-token")
    _, headers = _auth(client)
    bad = client.post("/maps/routes", headers=headers, json={"points": [
        {"longitude": 181, "latitude": 33.69}, {"longitude": 73.1, "latitude": 33.7},
    ]})
    assert bad.status_code == 422
    monkeypatch.setattr(maps_service.requests, "get", lambda *args, **kwargs: _Response({"features": [
        {"geometry": {"coordinates": [999, 0]}, "properties": {"name": "Invalid"}},
    ]}))
    result = client.get("/maps/places", headers=headers, params={"q": "Invalid"})
    assert result.status_code == 200
    assert result.json()["places"] == []


def test_manual_trip_is_owner_scoped_and_hands_off_to_canonical_work(client):
    _, owner = _auth(client)
    hub = _project(client, owner)
    body = {"project_id": hub["id"], "name": "Site visits", "origin": "user_entered", "mode": "driving",
            "stops": [{"label": "Depot", "longitude": 73.05, "latitude": 33.69},
                      {"label": "Client", "longitude": 73.1, "latitude": 33.7}]}
    created = client.post("/maps/trips", headers=owner, json=body)
    assert created.status_code == 201, created.text
    trip = created.json()
    assert trip["stops"] == body["stops"]
    assert len(client.get("/maps/trips", headers=owner).json()["trips"]) == 1
    _, outsider = _auth(client)
    assert client.get("/maps/trips", headers=outsider).json()["trips"] == []
    assert client.get(f"/maps/trips/{trip['id']}", headers=outsider).status_code == 404
    assert client.post(f"/maps/trips/{trip['id']}/investigate", headers=outsider).status_code == 404
    handoff = client.post(f"/maps/trips/{trip['id']}/investigate", headers=owner)
    assert handoff.status_code == 201, handoff.text
    assert handoff.json()["status"] == "pending"
    assert "Depot" in handoff.json()["goal"]
    assert handoff.json()["proof_available"] is False
    assert client.delete(f"/maps/trips/{trip['id']}", headers=owner).status_code == 204
    assert client.get(f"/maps/trips/{trip['id']}", headers=owner).status_code == 404


def test_manual_trip_rejects_provider_result_payload_and_foreign_hub(client):
    _, owner = _auth(client)
    _, outsider = _auth(client)
    foreign_hub = _project(client, outsider)
    body = {"project_id": foreign_hub["id"], "name": "Site visits", "origin": "user_entered",
            "stops": [{"label": "Depot", "longitude": 73.05, "latitude": 33.69},
                      {"label": "Client", "longitude": 73.1, "latitude": 33.7}]}
    assert client.post("/maps/trips", headers=owner, json=body).status_code == 404
    body["project_id"] = _project(client, owner)["id"]
    body["stops"][0]["provider"] = "mapbox"
    assert client.post("/maps/trips", headers=owner, json=body).status_code == 422
    body["stops"][0].pop("provider")
    body["stops"][0]["label"] = "   "
    assert client.post("/maps/trips", headers=owner, json=body).status_code == 422


def test_maps_optimization_reorders_only_intermediate_stops(client, monkeypatch):
    monkeypatch.setenv("FALCON_MAPBOX_ACCESS_TOKEN", "test-mapbox-token")
    calls = []

    def fake_get(url, *, params, **kwargs):
        calls.append((url, params))
        return _Response({"code": "Ok", "waypoints": [
            {"waypoint_index": 0}, {"waypoint_index": 2},
            {"waypoint_index": 1}, {"waypoint_index": 3},
        ], "trips": [{"distance": 2300, "duration": 420,
                     "geometry": {"coordinates": [[73.05, 33.69], [73.2, 33.8], [73.1, 33.7], [73.3, 33.9]]}}]})

    monkeypatch.setattr(maps_service.requests, "get", fake_get)
    _, headers = _auth(client)
    points = [{"longitude": lon, "latitude": lat} for lon, lat in
              [(73.05, 33.69), (73.1, 33.7), (73.2, 33.8), (73.3, 33.9)]]
    result = client.post("/maps/optimize", headers=headers, json={"points": points, "mode": "driving"})
    assert result.status_code == 200, result.text
    assert result.json()["order"] == [0, 2, 1, 3]
    assert result.json()["route"]["duration_s"] == 420
    assert "Opening hours and appointments are not considered" in result.json()["constraint_note"]
    assert calls[0][0].startswith("https://api.mapbox.com/optimized-trips/v1/mapbox/driving/")
    assert calls[0][1]["roundtrip"] == "false"
    assert calls[0][1]["source"] == "first" and calls[0][1]["destination"] == "last"
    assert client.post("/maps/optimize", headers=headers, json={"points": points[:2]}).status_code == 422


def test_maps_matrix_preserves_directionality_and_unreachable_cells(client, monkeypatch):
    monkeypatch.setenv("FALCON_MAPBOX_ACCESS_TOKEN", "test-mapbox-token")
    calls = []

    def fake_get(url, *, params, **kwargs):
        calls.append((url, params))
        return _Response({"code": "Ok", "durations": [[0, 120, None], [180, 0, 70], [None, 80, 0]],
                          "distances": [[0, 900, None], [1100, 0, 500], [None, 600, 0]]})

    monkeypatch.setattr(maps_service.requests, "get", fake_get)
    _, headers = _auth(client)
    points = [{"longitude": lon, "latitude": lat} for lon, lat in
              [(73.05, 33.69), (73.1, 33.7), (73.2, 33.8)]]
    result = client.post("/maps/matrix", headers=headers, json={"points": points, "mode": "walking"})
    assert result.status_code == 200, result.text
    assert result.json()["durations_s"][0][1] == 120
    assert result.json()["durations_s"][1][0] == 180
    assert result.json()["distances_m"][0][2] is None
    assert result.json()["element_count"] == 9
    assert "No straight-line fallback" in result.json()["note"]
    assert calls[0][0].startswith("https://api.mapbox.com/directions-matrix/v1/mapbox/walking/")
    assert calls[0][1]["annotations"] == "duration,distance"
    assert client.post("/maps/matrix", headers=headers, json={"points": points * 3}).status_code == 422


def test_maps_matrix_rejects_malformed_provider_shape(client, monkeypatch):
    monkeypatch.setenv("FALCON_MAPBOX_ACCESS_TOKEN", "test-mapbox-token")
    monkeypatch.setattr(maps_service.requests, "get", lambda *args, **kwargs: _Response({
        "code": "Ok", "durations": [[0, 100], [100, 0]], "distances": [[0, -5], [5, 0]],
    }))
    _, headers = _auth(client)
    result = client.post("/maps/matrix", headers=headers, json={"points": [
        {"longitude": 73.05, "latitude": 33.69}, {"longitude": 73.1, "latitude": 33.7},
    ]})
    assert result.status_code == 502


def test_saved_trip_schedule_uses_provider_legs_and_user_windows(client, monkeypatch):
    monkeypatch.setenv("FALCON_MAPBOX_ACCESS_TOKEN", "test-mapbox-token")
    monkeypatch.setattr(maps_service.requests, "get", lambda *args, **kwargs: _Response({
        "code": "Ok", "routes": [{"distance": 3000, "duration": 900,
            "geometry": {"coordinates": [[73.05, 33.69], [73.1, 33.7], [73.2, 33.8]]},
            "legs": [{"distance": 1000, "duration": 300}, {"distance": 2000, "duration": 600}]}],
    }))
    _, owner = _auth(client)
    hub = _project(client, owner)
    created = client.post("/maps/trips", headers=owner, json={
        "project_id": hub["id"], "name": "Appointments", "origin": "user_entered",
        "stops": [{"label": "Depot", "longitude": 73.05, "latitude": 33.69,
                   "dwell_minutes": 10},
                  {"label": "Client", "longitude": 73.1, "latitude": 33.7,
                   "window_start": "2026-09-29T09:30:00+00:00", "window_end": "2026-09-29T10:00:00+00:00",
                   "dwell_minutes": 15},
                  {"label": "Supplier", "longitude": 73.2, "latitude": 33.8,
                   "window_end": "2026-09-29T10:30:00+00:00"}],
    })
    assert created.status_code == 201, created.text
    trip = created.json()
    assert trip["stops"][1]["window_start"] == "2026-09-29T09:30:00+00:00"
    path = f"/maps/trips/{trip['id']}/schedule"
    _, outsider = _auth(client)
    assert client.post(path, headers=outsider, json={"departure_at": "2026-09-29T09:00:00Z"}).status_code == 404
    assert client.post(path, headers=owner, json={"departure_at": "2026-09-29T09:00:00"}).status_code == 422
    result = client.post(path, headers=owner, json={"departure_at": "2026-09-29T09:00:00Z"})
    assert result.status_code == 200, result.text
    schedule = result.json()
    assert schedule["provider"] == "mapbox"
    assert schedule["feasible_for_user_windows"] is True
    assert schedule["stops"][1]["wait_s"] == 900
    assert schedule["stops"][2]["arrival_at"] == "2026-09-29T09:55:00+00:00"
    assert schedule["stops"][2]["window_met"] is True
    assert "opening hours were not verified" in schedule["note"]


def test_saved_trip_schedule_reports_missed_window_and_missing_provider_legs(client, monkeypatch):
    monkeypatch.setenv("FALCON_MAPBOX_ACCESS_TOKEN", "test-mapbox-token")
    _, owner = _auth(client)
    hub = _project(client, owner)
    bad_window = client.post("/maps/trips", headers=owner, json={
        "project_id": hub["id"], "name": "Bad", "origin": "user_entered",
        "stops": [{"label": "A", "longitude": 73.05, "latitude": 33.69,
                   "window_start": "2026-09-29T10:00:00Z", "window_end": "2026-09-29T09:00:00Z"},
                  {"label": "B", "longitude": 73.1, "latitude": 33.7}],
    })
    assert bad_window.status_code == 422
    trip = client.post("/maps/trips", headers=owner, json={
        "project_id": hub["id"], "name": "Tight", "origin": "user_entered",
        "stops": [{"label": "A", "longitude": 73.05, "latitude": 33.69},
                  {"label": "B", "longitude": 73.1, "latitude": 33.7,
                   "window_end": "2026-09-29T09:05:00Z"}],
    }).json()
    path = f"/maps/trips/{trip['id']}/schedule"
    monkeypatch.setattr(maps_service.requests, "get", lambda *args, **kwargs: _Response({
        "code": "Ok", "routes": [{"distance": 1000, "duration": 600,
            "geometry": {"coordinates": [[73.05, 33.69], [73.1, 33.7]]},
            "legs": [{"distance": 1000, "duration": 600}]}],
    }))
    result = client.post(path, headers=owner, json={"departure_at": "2026-09-29T09:00:00Z"})
    assert result.status_code == 200, result.text
    assert result.json()["feasible_for_user_windows"] is False
    assert result.json()["stops"][1]["window_met"] is False
    monkeypatch.setattr(maps_service.requests, "get", lambda *args, **kwargs: _Response({
        "code": "Ok", "routes": [{"distance": 1000, "duration": 600,
            "geometry": {"coordinates": [[73.05, 33.69], [73.1, 33.7]]}}],
    }))
    assert client.post(path, headers=owner, json={"departure_at": "2026-09-29T09:00:00Z"}).status_code == 502


def test_trip_schedule_optimization_prioritizes_feasible_window_order(client, monkeypatch):
    monkeypatch.setenv("FALCON_MAPBOX_ACCESS_TOKEN", "test-mapbox-token")
    calls = []

    def fake_get(url, *, params, **kwargs):
        calls.append(url)
        return _Response({"code": "Ok",
            "durations": [[0, 1200, 300, 2000], [1200, 0, 600, 300],
                          [300, 300, 0, 900], [2000, 300, 900, 0]],
            "distances": [[0, 12000, 3000, 20000], [12000, 0, 6000, 3000],
                          [3000, 3000, 0, 9000], [20000, 3000, 9000, 0]]})

    monkeypatch.setattr(maps_service.requests, "get", fake_get)
    _, owner = _auth(client)
    hub = _project(client, owner)
    trip = client.post("/maps/trips", headers=owner, json={
        "project_id": hub["id"], "name": "Window test", "origin": "user_entered",
        "stops": [{"label": "Start", "longitude": 73.0, "latitude": 33.6},
                  {"label": "Deadline", "longitude": 73.1, "latitude": 33.7,
                   "window_end": "2026-09-29T09:15:00Z"},
                  {"label": "Flexible", "longitude": 73.2, "latitude": 33.8},
                  {"label": "Finish", "longitude": 73.3, "latitude": 33.9}],
    }).json()
    path = f"/maps/trips/{trip['id']}/optimize-schedule"
    _, outsider = _auth(client)
    assert client.post(path, headers=outsider, json={"departure_at": "2026-09-29T09:00:00Z"}).status_code == 404
    result = client.post(path, headers=owner, json={"departure_at": "2026-09-29T09:00:00Z"})
    assert result.status_code == 200, result.text
    plan = result.json()
    assert plan["order"] == [0, 2, 1, 3]
    assert plan["reachable_candidates"] == 2
    assert plan["feasible_candidates"] == 1
    assert plan["schedule"]["feasible_for_user_windows"] is True
    assert plan["schedule"]["stops"][2]["label"] == "Deadline"
    assert "does not save or change" in plan["note"]
    assert len(calls) == 1 and "/directions-matrix/" in calls[0]


def test_trip_schedule_optimization_reports_unreachable_routes(client, monkeypatch):
    monkeypatch.setenv("FALCON_MAPBOX_ACCESS_TOKEN", "test-mapbox-token")
    monkeypatch.setattr(maps_service.requests, "get", lambda *args, **kwargs: _Response({
        "code": "Ok", "durations": [[0, None], [None, 0]],
        "distances": [[0, None], [None, 0]],
    }))
    _, owner = _auth(client)
    hub = _project(client, owner)
    trip = client.post("/maps/trips", headers=owner, json={
        "project_id": hub["id"], "name": "Blocked roads", "origin": "user_entered",
        "stops": [{"label": "A", "longitude": 73.0, "latitude": 33.6},
                  {"label": "B", "longitude": 73.1, "latitude": 33.7}],
    }).json()
    result = client.post(f"/maps/trips/{trip['id']}/optimize-schedule", headers=owner,
                         json={"departure_at": "2026-09-29T09:00:00Z"})
    assert result.status_code == 502
    assert "No reachable" in result.text
