"""In production no user may get a shell or a debugger on the API host itself."""
from __future__ import annotations

import pytest

from app.config import get_settings


@pytest.fixture
def production(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "allow_host_shell", False)
    assert not settings.host_shell_allowed
    return settings


def _project(auth_client) -> str:
    res = auth_client.post("/api/projects", json={"name": "Shell test", "description": ""})
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_terminal_refuses_a_host_shell_in_production(auth_client, production):
    pid = _project(auth_client)
    res = auth_client.post("/api/pty/sessions", json={"project_id": pid})
    assert res.status_code == 403
    assert "cloud computer" in res.json()["detail"]


def test_debugger_refuses_in_production(auth_client, production):
    pid = _project(auth_client)
    res = auth_client.post("/api/debug/sessions", json={"project_id": pid, "adapter": "python", "program": "main.py"})
    assert res.status_code == 403


def test_host_shell_is_still_allowed_for_local_development(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    assert settings.host_shell_allowed
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "allow_host_shell", True)
    assert settings.host_shell_allowed
