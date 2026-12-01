import uuid

from app.agent.tools import execute_tool
from app.services.files import ensure_seed_files, project_root


def test_tool_read_write_search(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    from app.config import get_settings

    get_settings.cache_clear()
    pid = uuid.uuid4()
    ensure_seed_files(pid, "T")
    assert (project_root(pid) / "README.md").exists()

    listed = execute_tool(pid, "list_files", {})
    assert listed["ok"] is True

    written = execute_tool(pid, "write_file", {"path": "note.txt", "content": "kernel agent"})
    assert written["ok"] is True and written["modified"] is True

    read = execute_tool(pid, "read_file", {"path": "note.txt"})
    assert "kernel agent" in read["content"]

    search = execute_tool(pid, "search_code", {"query": "kernel"})
    assert search["ok"] is True
    assert any(h["path"] == "note.txt" for h in search["hits"])


def test_sandbox_fails_closed_without_docker(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("SANDBOX_ENABLED", "true")
    from app.config import get_settings
    from app.services import sandbox as sandbox_mod

    get_settings.cache_clear()
    monkeypatch.setattr(sandbox_mod, "docker_available", lambda: False)
    pid = uuid.uuid4()
    out = execute_tool(pid, "run_terminal", {"command": "python -c 'print(1)'", "approved": True})
    assert out["ok"] is False
    assert out["blocked"] is True
    assert out["executed"] is False
