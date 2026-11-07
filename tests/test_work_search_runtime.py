import time
from dataclasses import replace
from pathlib import Path

import pytest

from app.services.work_search_runtime import search_environment, search_in_subprocess


def test_actual_search_child_handles_missing_credentials_without_network(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    response = search_in_subprocess("No-network configuration check", 10)
    assert response["success"] is False
    assert response["error"] == "Search provider unavailable."


def test_production_search_routes_through_process_boundary(monkeypatch):
    from app.services import work_search_runtime
    calls = []
    monkeypatch.setattr(work_search_runtime, "settings", replace(work_search_runtime.settings, env="production"))
    monkeypatch.setattr(work_search_runtime, "search_in_subprocess", lambda query, timeout: calls.append((query, timeout)) or {"results": []})
    assert work_search_runtime.search_work_web("Production question", timeout_seconds=2.5) == {"results": []}
    assert calls == [("Production question", 2.5)]


def test_search_child_is_killed_at_wall_clock_deadline(monkeypatch):
    from app.services import work_search_runtime
    processes = []
    original = work_search_runtime.subprocess.Popen
    def capture(*args, **kwargs):
        process = original(*args, **kwargs)
        processes.append(process)
        return process
    monkeypatch.setattr(work_search_runtime.subprocess, "Popen", capture)
    child = Path(__file__).with_name("fixtures") / "work_search_slow.py"
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="invocation deadline"):
        search_in_subprocess("Question", 0.3, child_path=child)
    assert time.monotonic() - started < 4
    assert len(processes) == 1 and processes[0].poll() is not None


def test_search_child_returns_observed_evidence_without_live_provider():
    child = Path(__file__).with_name("fixtures") / "work_search_result.py"
    response = search_in_subprocess("Observed excerpt", 10, child_path=child)
    assert response["results"][0]["content"] == "Observed excerpt"


def test_search_process_receives_only_search_credential(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "synthetic-search-key")
    for key in ["OPENAI_API_KEY", "AWS_SECRET_ACCESS_KEY", "DATABASE_URL", "SECRET_KEY", "ALPE_API_KEY"]:
        monkeypatch.setenv(key, "unrelated-synthetic-secret")
    environment = search_environment()
    assert environment["TAVILY_API_KEY"] == "synthetic-search-key"
    assert environment["PYTHON_DOTENV_DISABLED"] == "1"
    assert {"OPENAI_API_KEY", "AWS_SECRET_ACCESS_KEY", "DATABASE_URL", "SECRET_KEY", "ALPE_API_KEY"}.isdisjoint(environment)


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_invalid_deadline_cannot_launch_search(timeout):
    with pytest.raises(ValueError):
        search_in_subprocess("Question", timeout)
