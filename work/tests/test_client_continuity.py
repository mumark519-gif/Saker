"""Two independent account sessions observe one canonical Hub and Work Run."""

from __future__ import annotations

from uuid import uuid4

from billing_support import grant_paid_code


def test_work_run_is_shared_across_same_account_sessions_not_other_accounts(client):
    suffix = uuid4().hex[:8]
    username = f"continuity-{suffix}"
    password = "testpassword"
    register = client.post("/register", json={
        "username": username, "password": password, "email": f"{suffix}@example.com",
    })
    assert register.status_code in {200, 201}, register.text
    desktop = client.post("/login", data={"username": username, "password": password},
                          headers={"User-Agent": "FalconDesktopTest/1"})
    mobile = client.post("/login", data={"username": username, "password": password},
                         headers={"User-Agent": "FalconMobileTest/1"})
    assert desktop.status_code == mobile.status_code == 200
    desktop_auth = {"Authorization": f"Bearer {desktop.json()['access_token']}"}
    mobile_auth = {"Authorization": f"Bearer {mobile.json()['access_token']}"}
    assert desktop_auth != mobile_auth
    grant_paid_code(client, desktop_auth)
    hub = client.post("/projects", headers=desktop_auth, json={"name": "Shared Hub", "description": ""})
    assert hub.status_code in {200, 201}, hub.text
    hub_id = hub.json()["id"]
    assert any(project["id"] == hub_id for project in client.get("/projects", headers=mobile_auth).json())
    created = client.post("/work/jobs", headers=desktop_auth, json={
        "project_id": hub_id, "goal": "Research safe migration options and verify the recommendation",
    })
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]
    listed = client.get("/work/jobs", headers=mobile_auth)
    assert listed.status_code == 200, listed.text
    assert any(job["id"] == job_id for job in listed.json()["jobs"])
    detail = client.get(f"/work/jobs/{job_id}", headers=mobile_auth)
    assert detail.status_code == 200
    assert detail.json()["project_id"] == hub_id
    assert detail.json()["proof_available"] is False
    outsider_suffix = uuid4().hex[:8]
    client.post("/register", json={"username": f"outside-{outsider_suffix}",
        "password": password, "email": f"{outsider_suffix}@example.com"})
    outsider = client.post("/login", data={"username": f"outside-{outsider_suffix}",
        "password": password})
    outsider_auth = {"Authorization": f"Bearer {outsider.json()['access_token']}"}
    assert client.get(f"/work/jobs/{job_id}", headers=outsider_auth).status_code == 404
    assert client.get("/work/jobs", headers=outsider_auth).json()["jobs"] == []
    logout = client.post("/account/logout", headers=mobile_auth)
    assert logout.status_code == 200, logout.text
    assert client.get(f"/work/jobs/{job_id}", headers=mobile_auth).status_code == 401
    assert client.get(f"/work/jobs/{job_id}", headers=desktop_auth).status_code == 200
