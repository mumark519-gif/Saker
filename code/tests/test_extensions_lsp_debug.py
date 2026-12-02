"""Unit tests for extension host, LSP/DAP adapters availability, billing webhook fail-closed."""


def test_extension_catalog(auth_client):
    res = auth_client.get("/api/extensions/catalog")
    assert res.status_code == 200
    items = res.json()["items"]
    assert isinstance(items, list)
    assert any(i["id"].startswith("saker.") for i in items)


def test_extension_install_uninstall(auth_client):
    catalog = auth_client.get("/api/extensions/catalog").json()["items"]
    assert catalog
    ext_id = catalog[0]["id"]
    inst = auth_client.post("/api/extensions/install", json={"extension_id": ext_id})
    assert inst.status_code == 200
    listed = auth_client.get("/api/extensions/installed").json()["extensions"]
    assert any(e["id"] == ext_id for e in listed)
    off = auth_client.post("/api/extensions/enable", json={"extension_id": ext_id, "enabled": False})
    assert off.status_code == 200
    un = auth_client.post("/api/extensions/uninstall", json={"extension_id": ext_id})
    assert un.status_code == 200


def test_lsp_servers_endpoint(auth_client):
    res = auth_client.get("/api/lsp/servers")
    assert res.status_code == 200
    assert "available" in res.json()
    assert isinstance(res.json()["available"], dict)


def test_debug_adapters_endpoint(auth_client):
    res = auth_client.get("/api/debug/adapters")
    assert res.status_code == 200
    body = res.json()["available"]
    assert "python" in body
    assert "node" in body


def test_billing_webhook_fails_without_provider(auth_client):
    res = auth_client.post("/api/billing/webhook", content=b"{}", headers={"Content-Type": "application/json"})
    assert res.status_code in {400, 503}


def test_github_webhook_ack(client):
    res = client.post("/api/github/webhook", json={"action": "ping"}, headers={"X-GitHub-Event": "ping"})
    assert res.status_code == 200
    assert res.json()["ok"] is True


def test_pty_sessions_list(auth_client):
    res = auth_client.get("/api/pty/sessions")
    assert res.status_code == 200
    assert "sessions" in res.json()


def test_catalog_has_working_categories(auth_client):
    items = auth_client.get("/api/extensions/catalog").json()["items"]
    by_cat = {}
    for item in items:
        by_cat.setdefault(item["category"], []).append(item)
    assert {"Themes", "Snippets", "Languages"} <= set(by_cat)
    # Every theme ships an editor theme and IDE colours, so it changes what you see.
    for item in by_cat["Themes"]:
        theme = item["contributes"]["themes"][0]
        assert theme["editor"]["base"] in {"vs", "vs-dark"}
        assert "--bg" in theme["cssVariables"]
    # Snippets have a prefix and a body for at least one language.
    for item in by_cat["Snippets"]:
        group = item["contributes"]["snippets"][0]
        assert group["languages"] and group["items"][0]["prefix"] and group["items"][0]["body"]


def test_runtime_includes_installed_snippets_and_themes(auth_client):
    assert auth_client.post("/api/extensions/install", json={"extension_id": "saker.snippets-python"}).status_code == 200
    assert auth_client.post("/api/extensions/install", json={"extension_id": "saker.theme-ember"}).status_code == 200
    runtime = auth_client.get("/api/extensions/installed").json()["runtime"]
    assert any("python" in g["languages"] for g in runtime["snippets"])
    assert any(t["id"] == "ember" for t in runtime["themes"])
