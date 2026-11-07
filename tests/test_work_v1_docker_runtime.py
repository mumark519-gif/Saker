"""Real Docker boundary check; skipped when no usable local daemon exists."""

from __future__ import annotations

import io
import shutil
import subprocess
import zipfile
from dataclasses import replace

import pytest
from test_finance_api import _auth

from app.services import code_execution


def _docker_ready() -> bool:
    executable = shutil.which("docker")
    if not executable:
        return False
    try:
        return subprocess.run(
            [executable, "image", "inspect", "falcon-code-sandbox:py311"],
            capture_output=True, timeout=8, check=False,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.mark.skipif(not _docker_ready(), reason="Falcon Docker sandbox image/daemon unavailable")
def test_work_v1_docker_sandbox_enforces_runtime_boundaries(client, db_session, monkeypatch):
    monkeypatch.setattr(code_execution, "settings", replace(
        code_execution.settings, code_execution_enabled=True, code_execution_backend="docker",
    ))
    username, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Docker sandbox probe"}).json()
    from billing_support import grant_paid_code
    grant_paid_code(client, headers)
    archive = io.BytesIO()
    probe = '''import errno
import os
import socket
from pathlib import Path

import pytest


def test_container_boundary():
    assert os.geteuid() == 65534
    assert "OPENAI_API_KEY" not in os.environ
    assert "AWS_SECRET_ACCESS_KEY" not in os.environ
    with pytest.raises(OSError):
        Path("/workspace/app.py").write_text("tampered = True\\n")
    with pytest.raises(OSError):
        Path("/etc/falcon-write-probe").write_text("tampered")
    with socket.socket() as connection:
        connection.settimeout(0.5)
        with pytest.raises(OSError) as error:
            connection.connect(("1.1.1.1", 53))
    assert error.value.errno in {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN}
'''
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("app.py", "answer = 2\n")
        handle.writestr("tests/test_sandbox.py", probe)
    proposed = client.post(
        f"/code/projects/{project['id']}/import", headers=headers,
        files={"archive": ("sandbox-probe.zip", archive.getvalue(), "application/zip")},
    )
    assert proposed.status_code == 200, proposed.text
    accepted = client.post(
        f"/code/projects/{project['id']}/proposals/{proposed.json()['id']}/accept",
        headers=headers, json={"expected_revision": 0},
    )
    assert accepted.status_code == 200, accepted.text
    result = code_execution.execute_workspace_command(db_session, project["id"], username, ["pytest", "-q"],
                                                      timeout_seconds=60)
    assert result["status"] == "completed", result
    assert result["exit_code"] == 0, result
    assert "1 passed" in result["stdout"]
