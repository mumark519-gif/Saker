"""Unit tests for extension host, LSP/DAP adapters availability, billing webhook fail-closed."""


def test_extension_catalog(auth_client):
    res = auth_client.get("/api/extensions/catalog")
    assert res.status_code == 200
    items = res.json()["items"]
    assert isinstance(items, list)
    assert any(i["id"].startswith("kernel.") for i in items)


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
