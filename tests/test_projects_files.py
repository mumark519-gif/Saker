def test_project_file_roundtrip(auth_client):
    proj = auth_client.post("/api/projects", json={"name": "Demo", "description": "d"})
    assert proj.status_code == 200
    pid = proj.json()["id"]

    tree = auth_client.get(f"/api/projects/{pid}/files/tree")
    assert tree.status_code == 200
    assert any(e["path"].endswith("main.py") for e in tree.json()["entries"])

    write = auth_client.put(
        f"/api/projects/{pid}/files/content",
        json={"path": "src/hello.py", "content": "print('hi')\n"},
    )
    assert write.status_code == 200

    read = auth_client.get(f"/api/projects/{pid}/files/content", params={"path": "src/hello.py"})
    assert read.status_code == 200
    assert "print('hi')" in read.json()["content"]

    # path traversal blocked
    bad = auth_client.get(f"/api/projects/{pid}/files/content", params={"path": "../secrets.txt"})
    assert bad.status_code == 400


def test_project_authorization(auth_client, client):
    proj = auth_client.post("/api/projects", json={"name": "Private"})
    pid = proj.json()["id"]

    other = client.post(
        "/api/auth/register",
        json={"email": "other@example.com", "password": "password123", "name": "O"},
    )
    csrf = other.headers["X-CSRF-Token"]
    denied = client.get(f"/api/projects/{pid}", headers={"X-CSRF-Token": csrf})
    assert denied.status_code == 404
