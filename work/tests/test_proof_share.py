"""Shareable proof receipts: owner-only to create, public to read, revocable, contents never exposed."""
from auth_support import _auth
from test_work_core import _project, _verified_plan

from app.services import work_core


def _proven_job(client, headers):
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers,
                      json={"project_id": project["id"], "goal": "Prepare a verified project summary."}).json()
    done = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert done["status"] == "completed" and done["proof_available"] is True
    return done


def test_owner_shares_a_verified_receipt_and_anyone_can_check_it(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    job = _proven_job(client, headers)

    assert client.get(f"/work/jobs/{job['id']}/proof/share", headers=headers).json() == {"token": None}
    token = client.post(f"/work/jobs/{job['id']}/proof/share", headers=headers).json()["token"]
    assert token and token.startswith(job["id"] + ".")
    # Sharing again returns the same link.
    assert client.post(f"/work/jobs/{job['id']}/proof/share", headers=headers).json()["token"] == token

    public = client.get(f"/work/receipts/{token}")  # no auth header
    assert public.status_code == 200, public.text
    body = public.json()
    assert body["checks_passed"] is True
    assert body["title"] and body["steps"] and len(body["digest"]) == 64
    assert body["receipt_id"] == job["id"][:8]
    # Titles and counts only: no step outputs, observations or deliverable contents.
    assert set(body) == {"receipt_id", "title", "verified_at", "steps", "evidence_records",
                         "deliverables", "checks_passed", "outcome_review", "accepted_by_owner", "digest", "issuer"}
    assert body["outcome_review"] == "passed" and body["accepted_by_owner"] is False
    assert all(set(step) == {"title", "evidence"} for step in body["steps"])


def test_revoking_turns_every_link_off(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    job = _proven_job(client, headers)
    token = client.post(f"/work/jobs/{job['id']}/proof/share", headers=headers).json()["token"]
    assert client.delete(f"/work/jobs/{job['id']}/proof/share", headers=headers).status_code == 200
    assert client.get(f"/work/receipts/{token}").status_code == 404
    fresh = client.post(f"/work/jobs/{job['id']}/proof/share", headers=headers).json()["token"]
    assert fresh != token and client.get(f"/work/receipts/{fresh}").status_code == 200


def test_forged_or_foreign_links_fail(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    _, stranger = _auth(client)
    job = _proven_job(client, owner)
    assert client.post(f"/work/jobs/{job['id']}/proof/share", headers=stranger).status_code == 404
    client.post(f"/work/jobs/{job['id']}/proof/share", headers=owner)
    assert client.get(f"/work/receipts/{job['id']}.forged-signature").status_code == 404
    assert client.get("/work/receipts/not-a-token").status_code == 404


def test_unverified_work_cannot_be_shared(client):
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers,
                      json={"project_id": project["id"], "goal": "Prepare a verified project summary."}).json()
    response = client.post(f"/work/jobs/{job['id']}/proof/share", headers=headers)
    assert response.status_code == 409
    assert "verification" in response.json()["detail"]
