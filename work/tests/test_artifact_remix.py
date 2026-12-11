"""Remix: anyone with a Saker account can make their own copy of something shared (like Claude)."""
from __future__ import annotations

from auth_support import _auth
from test_editable_artifacts import _other_auth


def test_shared_pages_offer_a_copy_and_copies_are_independent(client):
    _, owner = _auth(client)
    project = client.post("/projects", headers=owner, json={"name": "Shared", "description": ""}).json()
    doc = client.post("/artifacts/editable", headers=owner, json={
        "title": "Trip plan", "kind": "document", "project_id": project["id"], "content": "# Day 1\n\nLahore Fort"}).json()
    site = client.post("/artifacts/editable", headers=owner, json={
        "title": "My shop", "kind": "website", "project_id": project["id"], "content": "<!doctype html><html><body>Shop</body></html>"}).json()
    token = client.post(f"/artifacts/editable/{doc['id']}/share", headers=owner, json={"on": True}).json()["share_path"].rsplit("/", 1)[1]
    site_token = client.post(f"/artifacts/editable/{site['id']}/share", headers=owner, json={"on": True}).json()["share_path"].rsplit("/", 1)[1]

    shared = client.get(f"/api/v1/public/pages/{token}").text
    assert f'href="/#/copy/{token}"' in shared and "Make your own copy" in shared
    assert "Make your own copy" not in client.get(f"/api/v1/public/pages/{site_token}").text  # real sites stay untouched
    preview = client.post(f"/artifacts/editable/{doc['id']}/preview", headers=owner).json()["path"]
    assert "Make your own copy" not in client.get(preview).text  # not on private previews

    visitor = _other_auth(client)
    copy = client.post(f"/artifacts/shared/{token}/copy", headers=visitor)
    assert copy.status_code == 201, copy.text
    mine = copy.json()
    assert mine["title"] == "Trip plan (copy)" and mine["content"] == "# Day 1\n\nLahore Fort" and mine["id"] != doc["id"]
    # The copy is the visitor's; changing it doesn't touch the original.
    saved = client.put(f"/artifacts/editable/{mine['id']}", headers=visitor, json={
        "title": mine["title"], "content": "# Day 1\n\nBadshahi Mosque", "expected_version": 1, "project_id": None})
    assert saved.status_code == 200, saved.text
    assert client.get(f"/artifacts/editable/{doc['id']}", headers=owner).json()["content"] == "# Day 1\n\nLahore Fort"

    # Unshared, or a private preview link: nothing to copy.
    client.post(f"/artifacts/editable/{doc['id']}/share", headers=owner, json={"on": False})
    assert client.post(f"/artifacts/shared/{token}/copy", headers=visitor).status_code == 404
    assert client.post(f"/artifacts/shared/{preview.rsplit('/', 1)[1]}/copy", headers=visitor).status_code == 404
    assert client.post(f"/artifacts/shared/{site_token}/copy").status_code == 401
