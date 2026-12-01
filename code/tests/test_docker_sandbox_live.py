"""Docker-gated sandbox/fleet tests — skip when daemon/image unavailable."""

from __future__ import annotations

import shutil
import subprocess
import uuid

import pytest

pytestmark = pytest.mark.live


def _docker_ok() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        r = subprocess.run(["docker", "info"], capture_output=True, text=True, timeout=20, check=False)
        return r.returncode == 0
    except Exception:
        return False


def _image_ok() -> bool:
    r = subprocess.run(
        ["docker", "image", "inspect", "kernel-sandbox:local"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    return r.returncode == 0


requires_docker = pytest.mark.skipif(not _docker_ok(), reason="Docker engine not running")
requires_image = pytest.mark.skipif(not _image_ok(), reason="kernel-sandbox:local image missing")


@requires_docker
@requires_image
def test_sandbox_run_command_real(auth_client, tmp_path, monkeypatch):
    from app.config import get_settings
    from app.services import sandbox as sandbox_svc

    get_settings.cache_clear()
    settings = get_settings()
    assert settings.sandbox_enabled

    # Use a real project from API
    proj = auth_client.post("/api/projects", json={"name": f"docker-{uuid.uuid4().hex[:6]}"}).json()
    project_id = uuid.UUID(proj["id"])

    result = sandbox_svc.run_command(project_id, "python -c \"print('kernel-ok')\"", approved=True)
    assert result.blocked is False, result.reason
    assert result.ok is True
    assert "kernel-ok" in (result.stdout or "")


@requires_docker
@requires_image
def test_fleet_provision_and_terminate(auth_client):
    proj = auth_client.post("/api/projects", json={"name": f"fleet-{uuid.uuid4().hex[:6]}"}).json()
    res = auth_client.post("/api/fleet/sandboxes", json={"project_id": proj["id"]})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body.get("id")
    assert body.get("status") == "running", body
    assert body.get("container_id")
    term = auth_client.delete(f"/api/fleet/sandboxes/{body['id']}")
    assert term.status_code == 200
    assert term.json().get("status") == "stopped"
