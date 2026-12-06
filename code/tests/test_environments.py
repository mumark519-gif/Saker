def test_environments_keep_values_private_and_apply_per_project(auth_client):
    client = auth_client
    project = client.post("/api/projects", json={"name": "Env project"}).json()
    listed = client.get("/api/environments").json()["environments"]
    assert [e["id"] for e in listed] == ["default"]

    env = client.post("/api/environments", json={"name": "Staging", "network": "off", "setup": "pip install -r requirements.txt",
                                                  "variables": {"DATABASE_URL": "postgres://secret"}}).json()
    assert env["variables"] == ["DATABASE_URL"] and "secret" not in str(env)
    assert "secret" not in str(client.get("/api/environments").json())
    assert "secret" not in str(client.get("/api/preferences").json())
    assert client.post("/api/environments", json={"name": "Bad", "variables": {"1BAD": "x"}}).status_code == 422
    # The general preferences API can't overwrite environments.
    client.put("/api/preferences", json={"data": {"cloud_environments": []}})
    assert len(client.get("/api/environments").json()["environments"]) == 2

    chosen = client.put(f"/api/environments/projects/{project['id']}", json={"environment_id": env["id"]}).json()
    assert chosen["environment_id"] == env["id"]
    from app.db import SessionLocal
    from app.services import environments
    with SessionLocal() as db:
        full = environments.for_project(db, project["id"])
    assert full["env"] == {"DATABASE_URL": "postgres://secret"} and full["network"] == "off"

    # Changing one value keeps the others; null removes.
    client.put(f"/api/environments/{env['id']}", json={"name": "Staging", "variables": {"API_URL": "https://x", "DATABASE_URL": None}})
    assert client.get("/api/environments").json()["environments"][1]["variables"] == ["API_URL"]
    assert client.delete(f"/api/environments/{env['id']}").json() == {"ok": True}
    assert client.get(f"/api/environments/projects/{project['id']}").json() == {"environment_id": "default"}
