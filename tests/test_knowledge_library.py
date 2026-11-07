from uuid import uuid4

from test_finance_api import _auth

from app.models import AuditLogRecord
from app.services.vector_service import hybrid_search


def _upload(client, headers, name: str, text: str):
    response = client.post(
        "/files",
        headers=headers,
        files={"file": (name, text.encode(), "text/plain")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_knowledge_scope_search_reindex_and_delete_lifecycle(client, db_session):
    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Knowledge project", "description": ""}).json()
    selected = _upload(client, headers, "selected.txt", "The Zephyr margin target is exactly 37 percent.")
    excluded = _upload(client, headers, "excluded.txt", "The confidential acquisition name is Nightingale.")

    scoped = client.patch(
        f"/files/{selected['id']}/scope",
        headers=headers,
        json={"project_id": project["id"], "folder": "finance/forecasts"},
    )
    assert scoped.status_code == 200, scoped.text
    assert scoped.json()["folder"] == "finance/forecasts"

    search = client.post(
        "/knowledge/search",
        headers=headers,
        json={"query": "Zephyr Nightingale", "project_id": project["id"]},
    )
    assert search.status_code == 200
    result = search.json()
    assert result["scope_count"] == 1
    assert result["results"]
    assert {item["citation"]["document_id"] for item in result["results"]} == {selected["id"]}
    assert all("Nightingale" not in item["text"] for item in result["results"])

    reindexed = client.post(f"/files/{selected['id']}/reindex", headers=headers)
    assert reindexed.status_code == 200
    assert reindexed.json()["index_revision"] == 2
    assert reindexed.json()["indexed_at"]

    assert client.delete(f"/files/{excluded['id']}", headers=headers).status_code == 200
    assert hybrid_search("pytestuser", "Nightingale", document_ids=[excluded["id"]]) == []
    events = {record.event for record in db_session.query(AuditLogRecord).all()}
    assert {"knowledge.document.scope_updated", "knowledge.document.reindexed", "knowledge.document.deleted"} <= events


def test_knowledge_scope_rejects_foreign_project_and_unsafe_folder(client):
    _, headers = _auth(client)
    document = _upload(client, headers, "scope.txt", "Scope ownership evidence.")
    suffix = uuid4().hex[:8]
    username = f"knowledge-other-{suffix}"
    client.post(
        "/register",
        json={"username": username, "password": "testpassword", "email": f"{suffix}@example.com"},
    )
    token = client.post("/login", data={"username": username, "password": "testpassword"}).json()["access_token"]
    other = {"Authorization": f"Bearer {token}"}
    project = client.post("/projects", headers=other, json={"name": "Private", "description": ""}).json()

    assert client.post(f"/files/{document['id']}/reindex", headers=other).status_code == 404
    assert client.delete(f"/files/{document['id']}", headers=other).status_code == 404
    owner_files = client.get("/files", headers=headers)
    assert owner_files.status_code == 200
    assert document["id"] in owner_files.text

    assert (
        client.patch(
            f"/files/{document['id']}/scope",
            headers=headers,
            json={"project_id": project["id"], "folder": "safe"},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/files/{document['id']}/scope",
            headers=headers,
            json={"project_id": None, "folder": "../private"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/knowledge/search",
            headers=other,
            json={"query": "Scope ownership", "document_ids": [document["id"]]},
        ).json()["scope_count"]
        == 0
    )
