from uuid import uuid4

from test_finance_api import _auth

from app.models import AuditLogRecord


def _other_auth(client):
    suffix = uuid4().hex[:8]
    username = f"artifact-other-{suffix}"
    client.post(
        "/register",
        json={"username": username, "password": "testpassword", "email": f"{suffix}@example.com"},
    )
    token = client.post("/login", data={"username": username, "password": "testpassword"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_editable_artifact_versions_restore_exports_and_scope(client, db_session):
    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Artifact project", "description": ""}).json()
    created = client.post(
        "/artifacts/editable",
        headers=headers,
        json={
            "title": "Investment memo",
            "kind": "memo",
            "project_id": project["id"],
            "content": "# Thesis\n\nInitial evidence.",
        },
    )
    assert created.status_code == 201, created.text
    artifact = created.json()
    assert artifact["current_version"] == 1

    saved = client.put(
        f"/artifacts/editable/{artifact['id']}",
        headers=headers,
        json={
            "title": "Investment memo",
            "project_id": project["id"],
            "content": "# Thesis\n\nUpdated evidence.\n- Risk one",
            "expected_version": 1,
        },
    )
    assert saved.status_code == 200
    assert saved.json()["current_version"] == 2
    assert (
        client.put(
            f"/artifacts/editable/{artifact['id']}",
            headers=headers,
            json={"title": "Stale", "content": "overwrite", "expected_version": 1},
        ).status_code
        == 409
    )

    versions = client.get(f"/artifacts/editable/{artifact['id']}/versions", headers=headers).json()["versions"]
    assert [item["version"] for item in versions] == [2, 1]
    restored = client.post(
        f"/artifacts/editable/{artifact['id']}/restore",
        headers=headers,
        json={"version": 1, "expected_version": 2},
    )
    assert restored.status_code == 200
    assert restored.json()["current_version"] == 3
    assert restored.json()["content"] == "# Thesis\n\nInitial evidence."

    for export_format, content_type in (
        ("md", "text/markdown"),
        ("html", "text/html"),
        ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ):
        exported = client.get(f"/artifacts/editable/{artifact['id']}/export/{export_format}", headers=headers)
        assert exported.status_code == 200
        assert content_type in exported.headers["content-type"]
        assert exported.content

    other = _other_auth(client)
    assert client.get(f"/artifacts/editable/{artifact['id']}", headers=other).status_code == 404
    assert client.get(f"/artifacts/editable/{artifact['id']}/versions", headers=other).status_code == 404
    assert client.get(f"/artifacts/editable/{artifact['id']}/export/md", headers=other).status_code == 404
    assert client.put(
        f"/artifacts/editable/{artifact['id']}", headers=other,
        json={"title": "Unauthorized", "content": "overwrite", "expected_version": 3},
    ).status_code == 404
    assert client.post(
        f"/artifacts/editable/{artifact['id']}/restore", headers=other,
        json={"version": 2, "expected_version": 3},
    ).status_code == 404
    assert client.delete(f"/artifacts/editable/{artifact['id']}", headers=other).status_code == 404
    retained = client.get(f"/artifacts/editable/{artifact['id']}", headers=headers).json()
    assert retained["current_version"] == 3
    assert retained["content"] == "# Thesis\n\nInitial evidence."
    assert len(client.get(f"/artifacts/editable/{artifact['id']}/versions", headers=headers).json()["versions"]) == 3
    assert client.delete(f"/artifacts/editable/{artifact['id']}", headers=headers).status_code == 204
    events = {record.event for record in db_session.query(AuditLogRecord).all()}
    assert {"artifact.created", "artifact.saved", "artifact.deleted"} <= events


def test_editable_artifact_rejects_foreign_project_and_oversized_content(client):
    _, headers = _auth(client)
    other = _other_auth(client)
    project = client.post("/projects", headers=other, json={"name": "Private", "description": ""}).json()
    assert (
        client.post(
            "/artifacts/editable",
            headers=headers,
            json={"title": "No access", "kind": "document", "project_id": project["id"]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/artifacts/editable",
            headers=headers,
            json={"title": "Too large", "kind": "document", "content": "x" * (2 * 1024 * 1024 + 1)},
        ).status_code
        == 422
    )
