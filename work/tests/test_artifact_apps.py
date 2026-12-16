"""Shared pages install like apps: a trusted shell with a manifest, the page itself still sandboxed."""
from __future__ import annotations

from auth_support import _auth


def _shared_site(client, title="Budget <tool>"):
    _, owner = _auth(client)
    project = client.post("/projects", headers=owner, json={"name": "Apps", "description": ""}).json()
    site = client.post("/artifacts/editable", headers=owner, json={
        "title": title, "kind": "website", "project_id": project["id"],
        "content": "<!doctype html><html><body>Hi</body></html>"}).json()
    path = client.post(f"/artifacts/editable/{site['id']}/share", headers=owner, json={"on": True}).json()["share_path"]
    return owner, site, path.rsplit("/", 1)[1]


def test_shared_page_has_an_installable_shell_and_manifest(client):
    owner, site, token = _shared_site(client)
    shell = client.get(f"/api/v1/public/pages/{token}/app")
    assert shell.status_code == 200
    assert f'rel="manifest" href="/api/v1/public/pages/{token}/manifest.webmanifest"' in shell.text
    assert f'<iframe src="/p/{token}"' in shell.text
    assert "Budget &lt;tool&gt;" in shell.text and "<tool>" not in shell.text  # title is escaped
    csp = shell.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "frame-src 'self'" in csp

    manifest = client.get(f"/api/v1/public/pages/{token}/manifest.webmanifest")
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    data = manifest.json()
    assert data["name"] == "Budget <tool>" and data["display"] == "standalone"
    assert data["start_url"] == f"/api/v1/public/pages/{token}/app"
    assert {i["sizes"] for i in data["icons"]} >= {"192x192", "512x512"}

    # Stop sharing → the app stops working too.
    client.post(f"/artifacts/editable/{site['id']}/share", headers=owner, json={"on": False})
    assert client.get(f"/api/v1/public/pages/{token}/app").status_code == 404
    assert client.get(f"/api/v1/public/pages/{token}/manifest.webmanifest").status_code == 404


def test_private_previews_and_unknown_links_cannot_be_installed(client):
    owner, site, _ = _shared_site(client)
    preview = client.post(f"/artifacts/editable/{site['id']}/preview", headers=owner).json()["path"]
    pv = preview.rsplit("/", 1)[1]
    assert client.get(f"/api/v1/public/pages/{pv}/app").status_code == 404
    assert client.get("/api/v1/public/pages/not-a-real-token-123456/app").status_code == 404
