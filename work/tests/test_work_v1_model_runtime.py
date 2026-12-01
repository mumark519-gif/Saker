from __future__ import annotations

import time
from pathlib import Path

import pytest

from app.services.work_v1_model_runtime import _generate_in_subprocess, _model_environment


def test_work_v1_model_process_is_killed_at_its_wall_clock_limit():
    child = Path(__file__).with_name("fixtures") / "work_v1_slow_model.py"
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="invocation deadline"):
        _generate_in_subprocess("task", "prompt", "falcon", "falcon-core", 64, 0.3,
                                child_path=child)
    assert time.monotonic() - started < 4


def test_work_v1_model_process_returns_exact_budgeted_route():
    answer, route = _generate_in_subprocess(
        "Explain this test", "Say hello in one sentence.", "falcon", "falcon-core", 64, 15,
    )
    assert answer
    assert route.provider == "falcon"
    assert route.model == "falcon-core"


def test_work_v1_model_child_receives_only_selected_provider_credentials(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "selected-test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unrelated-test-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "unrelated-test-secret")
    monkeypatch.setenv("SECRET_KEY", "unrelated-test-secret")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unrelated-test-db")
    environment = _model_environment("openai")
    assert environment["OPENAI_API_KEY"] == "selected-test-key"
    assert environment["PYTHON_DOTENV_DISABLED"] == "1"
    assert {"ANTHROPIC_API_KEY", "AWS_SECRET_ACCESS_KEY", "SECRET_KEY", "DATABASE_URL"}.isdisjoint(environment)


def test_model_child_startup_failure_returns_only_sanitized_error_type(monkeypatch, capsys):
    import builtins
    import io
    import json
    import sys

    from app.services import work_v1_model_child

    original_import = builtins.__import__

    def fail_model_import(name, *args, **kwargs):
        if name == "app.intelligence.model_router":
            raise ModuleNotFoundError("private-fixture-startup-details")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_model_import)
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    assert work_v1_model_child.main() == 1
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "private-fixture-startup-details" not in captured.out
    assert json.loads(captured.out.removeprefix(work_v1_model_child.RESULT_PREFIX)) == {
        "ok": False, "error_type": "ModuleNotFoundError",
    }
