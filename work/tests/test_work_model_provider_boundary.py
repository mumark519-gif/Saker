from pathlib import Path

import pytest

from app.services.work_v1_model_runtime import _generate_in_subprocess, _model_environment


@pytest.mark.parametrize("task,complexity", [("mode-fast", "simple"), ("mode-reasoning", "complex")])
def test_work_mode_reaches_actual_child_process(monkeypatch, task, complexity):
    from dataclasses import replace

    from app.services import work_v1_model_runtime as runtime
    monkeypatch.setenv("GOOGLE_API_KEY", "synthetic-gemini-process-key")
    monkeypatch.setenv("GEMINI_MODEL", "synthetic-gemini-model")
    monkeypatch.setattr(runtime, "settings", replace(runtime.settings, env="production"))
    child = Path(__file__).with_name("fixtures") / "work_model_environment_probe.py"
    original = runtime._generate_in_subprocess
    def execute(*args, **kwargs):
        return original(*args, child_path=child, **kwargs)
    monkeypatch.setattr(runtime, "_generate_in_subprocess", execute)
    answer, route = runtime.generate_work_model(
        task, "Offline mode probe", "gemini", "synthetic-gemini-model", 64, 10,
        domain="research", complexity=complexity,
    )
    assert answer == "Scoped process verified."
    assert route.provider == "gemini"


def test_gemini_route_uses_scoped_environment_in_real_child(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "synthetic-gemini-process-key")
    monkeypatch.setenv("GEMINI_MODEL", "synthetic-gemini-model")
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DATABASE_URL", "SECRET_KEY", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "synthetic-unrelated-value")
    child = Path(__file__).with_name("fixtures") / "work_model_environment_probe.py"
    answer, route = _generate_in_subprocess(
        "Verify isolation", "Offline environment probe", "gemini", "synthetic-gemini-model", 64, 10,
        child_path=child, domain="research", complexity=None, profile=None,
    )
    assert answer == "Scoped process verified."
    assert route.provider == "gemini"
    assert route.model == "synthetic-gemini-model"


def test_other_provider_does_not_receive_gemini_credentials(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "synthetic-gemini-process-key")
    monkeypatch.setenv("GEMINI_MODEL", "synthetic-gemini-model")
    assert {"GOOGLE_API_KEY", "GEMINI_MODEL"}.isdisjoint(_model_environment("openai"))


def test_unknown_provider_is_rejected_before_child_launch():
    with pytest.raises(RuntimeError, match="not permitted"):
        _model_environment("unconfigured-provider")


@pytest.mark.parametrize("task", ["spoof-provider", "spoof-model"])
def test_real_child_cannot_replace_budgeted_provider_or_model(monkeypatch, task):
    monkeypatch.setenv("GOOGLE_API_KEY", "synthetic-gemini-process-key")
    monkeypatch.setenv("GEMINI_MODEL", "synthetic-gemini-model")
    child = Path(__file__).with_name("fixtures") / "work_model_environment_probe.py"
    with pytest.raises(RuntimeError, match="unbudgeted route"):
        _generate_in_subprocess(
            task, "Offline environment probe", "gemini", "synthetic-gemini-model", 64, 10,
            child_path=child, domain="research", complexity=None, profile=None,
        )
