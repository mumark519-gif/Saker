from __future__ import annotations

import pytest
from test_finance_api import _auth
from test_work_core import _project

from app.services.geojson_layer import query_layer, validate_layer

LAYER = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "geometry": {"type": "Point", "coordinates": [73.05, 33.69]},
     "properties": {"name": "Depot", "capacity": 10}},
    {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[
        [73.0, 33.6], [73.2, 33.6], [73.2, 33.8], [73.0, 33.6],
    ]]}, "properties": {"name": "Service area"}},
]}


def test_geojson_layer_validates_geometry_and_bounds():
    clean, bbox = validate_layer(LAYER)
    assert bbox == [73.0, 33.6, 73.2, 33.8]
    assert len(clean["features"]) == 2
    invalid = {"type": "FeatureCollection", "features": [{"type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [[
            [73.0, 33.6], [73.2, 33.6], [73.2, 33.8], [73.1, 33.7],
        ]]}, "properties": {}}]}
    with pytest.raises(ValueError, match="closed"):
        validate_layer(invalid)
    with pytest.raises(ValueError, match="WGS84"):
        validate_layer({**LAYER, "crs": {"type": "name", "properties": {"name": "EPSG:3857"}}})
    with pytest.raises(ValueError, match="1–200"):
        validate_layer({"type": "FeatureCollection", "features": []})


def test_spatial_query_checks_full_layer_and_polygon_holes():
    features = [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [73.05, 33.69]},
         "properties": {"name": "Depot"}},
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [
            [[73.0, 33.6], [73.2, 33.6], [73.2, 33.8], [73.0, 33.8], [73.0, 33.6]],
            [[73.04, 33.68], [73.06, 33.68], [73.06, 33.70], [73.04, 33.70], [73.04, 33.68]],
        ]}, "properties": {"name": "Area with exclusion"}},
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[73.0, 33.6], [73.2, 33.8]]},
         "properties": {}},
    ]
    clean, _ = validate_layer({"type": "FeatureCollection", "features": features})
    result = query_layer(clean, 73.05, 33.69, 100)
    assert result["evaluated_features"] == 3
    assert result["unsupported_line_features"] == 1
    assert [item["properties"].get("name") for item in result["matches"]] == ["Depot"]
    outside_hole = query_layer(clean, 73.1, 33.7, 100)
    assert [item["match"] for item in outside_hole["matches"]] == ["inside_polygon"]
    assert query_layer(clean, 73.5, 33.7, 100)["matches"] == []
    antimeridian = {"type": "FeatureCollection", "features": [{"type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [[
            [179.5, 10], [-179.5, 10], [-179.5, 11], [179.5, 11], [179.5, 10],
        ]]}, "properties": {}}]}
    clean_crossing, _ = validate_layer(antimeridian)
    assert query_layer(clean_crossing, -179.9, 10.5, 0)["matches"][0]["match"] == "inside_polygon"


def test_map_layers_are_owned_bounded_and_retrievable(client):
    _, owner = _auth(client)
    hub = _project(client, owner)
    created = client.post("/maps/layers", headers=owner, json={
        "project_id": hub["id"], "name": "Field sites", "geojson": LAYER,
    })
    assert created.status_code == 201, created.text
    metadata = created.json()
    assert metadata["source"] == "user_upload"
    assert metadata["feature_count"] == 2
    assert "geojson" not in metadata
    detail = client.get(f"/maps/layers/{metadata['id']}", headers=owner)
    assert detail.status_code == 200, detail.text
    assert detail.json()["geojson"]["features"][0]["properties"]["name"] == "Depot"
    _, outsider = _auth(client)
    assert client.get("/maps/layers", headers=outsider).json()["layers"] == []
    assert client.get(f"/maps/layers/{metadata['id']}", headers=outsider).status_code == 404
    assert client.delete(f"/maps/layers/{metadata['id']}", headers=outsider).status_code == 404
    assert client.delete(f"/maps/layers/{metadata['id']}", headers=owner).status_code == 204
    assert client.get(f"/maps/layers/{metadata['id']}", headers=owner).status_code == 404


def test_map_layer_rejects_foreign_hub_and_unsupported_geometry(client):
    _, owner = _auth(client)
    _, outsider = _auth(client)
    foreign = _project(client, outsider)
    body = {"project_id": foreign["id"], "name": "Data", "geojson": LAYER}
    assert client.post("/maps/layers", headers=owner, json=body).status_code == 404
    body["project_id"] = _project(client, owner)["id"]
    body["geojson"] = {"type": "FeatureCollection", "features": [{"type": "Feature",
        "geometry": {"type": "GeometryCollection", "geometries": []}, "properties": {}}]}
    assert client.post("/maps/layers", headers=owner, json=body).status_code == 422


def test_map_layer_can_handoff_bounded_context_to_work(client):
    _, owner = _auth(client)
    hub = _project(client, owner)
    layer = client.post("/maps/layers", headers=owner, json={
        "project_id": hub["id"], "name": "Field sites", "geojson": LAYER,
    }).json()
    path = f"/maps/layers/{layer['id']}/investigate"
    _, outsider = _auth(client)
    assert client.post(path, headers=outsider, json={"question": "Where should we open next?"}).status_code == 404
    assert client.post(path, headers=owner, json={"question": "short"}).status_code == 422
    handoff = client.post(path, headers=owner, json={"question": "Which depot is best for our service area?"})
    assert handoff.status_code == 201, handoff.text
    run = handoff.json()
    assert run["status"] == "pending"
    assert run["project_id"] == hub["id"]
    assert "Service area" in run["goal"]
    assert "bounded sample" in run["goal"]
    assert "Sample of 2 of 2 features" in run["goal"]
    assert run["proof_available"] is False


def test_map_layer_spatial_query_is_owner_scoped_and_validated(client):
    _, owner = _auth(client)
    hub = _project(client, owner)
    layer = client.post("/maps/layers", headers=owner, json={
        "project_id": hub["id"], "name": "Field sites", "geojson": LAYER,
    }).json()
    path = f"/maps/layers/{layer['id']}/query"
    params = {"longitude": 73.05, "latitude": 33.69, "radius_m": 500}
    result = client.get(path, headers=owner, params=params)
    assert result.status_code == 200, result.text
    assert result.json()["source"] == "user_upload"
    assert result.json()["evaluated_features"] == 2
    assert result.json()["matches"][0]["properties"]["name"] == "Depot"
    _, outsider = _auth(client)
    assert client.get(path, headers=outsider, params=params).status_code == 404
    assert client.get(path, headers=owner, params={**params, "radius_m": 100_000}).status_code == 422


def test_map_layer_work_handoff_recomputes_full_spatial_query(client):
    _, owner = _auth(client)
    hub = _project(client, owner)
    features = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [73.05, 33.69]},
                 "properties": {"name": f"Site {index}"}} for index in range(25)]
    layer = client.post("/maps/layers", headers=owner, json={"project_id": hub["id"],
        "name": "All sites", "geojson": {"type": "FeatureCollection", "features": features}}).json()
    path = f"/maps/layers/{layer['id']}/investigate"
    assert client.post(path, headers=owner, json={"question": "Which sites deserve priority?",
        "longitude": 73.05}).status_code == 422
    handoff = client.post(path, headers=owner, json={"question": "Which sites deserve priority?",
        "longitude": 73.05, "latitude": 33.69, "radius_m": 100})
    assert handoff.status_code == 201, handoff.text
    goal = handoff.json()["goal"]
    assert "Evaluated features: 25" in goal
    assert "Matching features: 25" in goal
    assert "Site 24" in goal
    assert "untrusted data" in goal
