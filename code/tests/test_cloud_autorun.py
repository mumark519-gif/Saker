"""On Saker's own cloud computer commands run without asking, like Claude Code on the web; anything that reaches
outside it, or wipes the project, still asks. Your own computer keeps the careful rule."""
from __future__ import annotations

import uuid

import pytest

from app.services import bridge, cloud_box, sandbox

PROJECT = uuid.uuid4()


@pytest.fixture
def on_cloud(monkeypatch):
    monkeypatch.setattr(cloud_box, "enabled", lambda: True)
    monkeypatch.setattr(bridge, "is_local", lambda project_id: False)


@pytest.mark.parametrize("command", [
    "python -m venv .venv && .venv/bin/pip install 'Flask>=3.1,<4'",
    "npm install && npm run build",
    "npx create-vite@latest web -- --template react",
    "rm -rf node_modules dist",
    "pip install -r requirements.txt; pytest -q",
    "curl -fsSL https://example.com/data.json -o data.json",
    "git commit -am 'save' && git status",
])
def test_everyday_commands_just_run_on_the_cloud_computer(on_cloud, command):
    assert not sandbox.needs_approval_here(PROJECT, command)


@pytest.mark.parametrize("command", [
    "git push origin main", "npm run build && npm publish", "vercel --prod", "railway up", "fly deploy",
    "ssh user@server 'ls'", "scp a.txt user@host:/tmp", "terraform apply", "gh pr merge 12",
    "rm -rf .", "rm -rf /", "rm -rf ~", "cd x && rm -fr *", "docker push me/app",
])
def test_reaching_outside_or_wiping_still_asks(on_cloud, command):
    assert sandbox.needs_approval_here(PROJECT, command)


def test_own_computer_keeps_asking(monkeypatch):
    monkeypatch.setattr(cloud_box, "enabled", lambda: True)
    monkeypatch.setattr(bridge, "is_local", lambda project_id: True)
    assert sandbox.needs_approval_here(PROJECT, "npm install")


def test_without_a_cloud_computer_keeps_asking(monkeypatch):
    monkeypatch.setattr(cloud_box, "enabled", lambda: False)
    monkeypatch.setattr(bridge, "is_local", lambda project_id: False)
    assert sandbox.needs_approval_here(PROJECT, "npm install")
