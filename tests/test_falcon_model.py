import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.model.core import generate_core
from app.model.runtime import runtime
from app.services.ai.providers import router

client = TestClient(app)


@pytest.mark.parametrize("payload,expected", [
    ({"models": [{"name": "falcon:latest"}]}, True),
    ({"models": [{"model": "falcon:latest"}]}, True),
    ({"models": [{"name": "falcon:other"}]}, False),
    ({"models": [{"name": "unrelated:latest"}]}, False),
    ({"models": []}, False),
    ({"models": None}, False),
    ({"models": [None, {"name": 42}]}, False),
    ([], False),
])
def test_ollama_availability_requires_configured_model(monkeypatch, payload, expected):
    from types import SimpleNamespace

    from app.model import backends

    monkeypatch.setattr(backends, "settings", SimpleNamespace(
        env="development", falcon_ollama_host="http://localhost:11434",
        falcon_ollama_model="falcon",
    ))
    monkeypatch.setattr(backends, "_http_json", lambda *args, **kwargs: payload)
    assert backends.OllamaBackend().available() is expected


def test_falcon_core_answers_without_external_keys():
    text = generate_core("user: Design a SaaS architecture\n", model="falcon-core", variant="plan")
    assert "Plan" in text or "Goal" in text
    assert "SaaS" in text or "architecture" in text.lower() or "slices" in text.lower()


def test_falcon_provider_is_always_available():
    assert "falcon" in router.available()
    response = router.generate("user: Hello Falcon\n", provider="falcon")
    assert response.provider == "falcon"
    assert response.text


def test_models_and_help_api():
    models = client.get("/api/models")
    assert models.status_code == 200
    payload = models.json()
    assert payload["provider"] == "falcon"
    assert payload["core"] is True
    ids = {item["id"] for item in payload["models"]}
    assert "falcon-core" in ids

    help_response = client.get("/api/help")
    assert help_response.status_code == 200
    assert help_response.json()["articles"]


def test_runtime_status_lists_first_party_models():
    status = runtime.status()
    assert status["backend"] == "core"
    assert any(model["id"] == "falcon-code" for model in status["models"])


def test_runtime_cache_cannot_mask_backend_switch_or_mutable_weights(monkeypatch):
    import importlib
    from dataclasses import replace

    from app.model.cache import ResponseCache

    module = importlib.import_module("app.model.runtime")
    instance = module.FalconRuntime()
    monkeypatch.setattr(module, "response_cache", ResponseCache())
    monkeypatch.setattr(module, "settings", replace(module.settings, falcon_enable_cache=True))
    monkeypatch.setattr(instance, "active_backend_name", lambda: "core")
    monkeypatch.setattr(module, "generate_core", lambda *args, **kwargs: "core answer")
    assert instance.generate("same prompt") == ("core answer", "core")
    assert instance.generate("same prompt") == ("core answer", "cache")
    monkeypatch.setattr(instance, "active_backend_name", lambda: "ollama")
    answers = iter(["checkpoint one", "checkpoint two"])
    monkeypatch.setattr(instance.ollama, "generate", lambda *args, **kwargs: next(answers))
    assert instance.generate("same prompt") == ("checkpoint one", "ollama")
    assert instance.generate("same prompt") == ("checkpoint two", "ollama")


def test_models_api_does_not_claim_verified_proprietary_weights():
    for path in ("/api/models", "/api/models/status"):
        response = client.get(path)
        assert response.status_code == 200
        status = response.json()
        assert status["status_scope"] == "backend_selection_not_inference_or_weight_verification"
        assert status["model_provenance"] == {
            "ownership": "unverified",
            "weights_verified": False,
            "inference_verified": False,
            "core_kind": "deterministic_application_logic_not_trained_weights",
        }
