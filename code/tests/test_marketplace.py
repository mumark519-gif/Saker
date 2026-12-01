def test_marketplace_catalog_public(client):
    res = client.get("/api/marketplace/catalog")
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) >= 3
    assert any(i["kind"] == "skill-pack" for i in items)


def test_marketplace_install_and_skills(auth_client):
    cat = auth_client.get("/api/marketplace/catalog").json()["items"]
    installable = next(i for i in cat if i.get("installable"))
    res = auth_client.post("/api/marketplace/install", json={"plugin_id": installable["id"]})
    assert res.status_code == 200, res.text
    installed = auth_client.get("/api/marketplace/installed")
    assert installable["id"] in installed.json()["installed"]

    skills = auth_client.get("/api/marketplace/skills")
    assert skills.status_code == 200
    assert any(s["name"] == "code-review" for s in skills.json()["skills"])


def test_pricing_matrix_and_faq(client):
    res = client.get("/api/billing/plans")
    assert res.status_code == 200
    body = res.json()
    assert "matrix" in body and len(body["matrix"]) > 10
    assert "faq" in body and len(body["faq"]) >= 5
    assert "individuals" in body and "business" in body
