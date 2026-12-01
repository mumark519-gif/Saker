from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.api import system
from app.core.settings import settings, validate_production_settings
from app.main import app

client = TestClient(app)


def test_public_api_prefix_is_supported():
    response = client.get("/api/system/health")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")
    assert response.json()["status"] == "ok"


def test_security_headers_are_present():
    response = client.get("/api/system/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "strict-origin" in response.headers["Referrer-Policy"]


def test_readiness_is_unavailable_when_database_fails(monkeypatch):
    monkeypatch.setattr(system, "_database_ok", lambda: False)
    response = client.get("/api/system/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert response.json()["database"] == "error"


def test_readiness_is_unavailable_when_redis_fails(monkeypatch):
    monkeypatch.setattr(system, "_database_ok", lambda: True)
    monkeypatch.setattr(system, "_redis_ok", lambda: False)
    response = client.get("/api/system/ready")
    assert response.status_code == 503
    assert response.json()["redis"] == "error"


def test_readiness_requires_current_migration_revision(monkeypatch):
    monkeypatch.setattr(system, "_database_ok", lambda: True)
    monkeypatch.setattr(system, "_redis_ok", lambda: True)
    monkeypatch.setattr(system, "_schema_head", lambda: "0038_company_news_entities")
    monkeypatch.setattr(system, "_schema_revision", lambda: "0003_platform_completion")
    stale = client.get("/api/system/ready")
    assert stale.status_code == 503
    assert stale.json()["schema"] == "outdated_or_unavailable"
    assert stale.json()["schema_expected"] == "0038_company_news_entities"
    monkeypatch.setattr(system, "_schema_revision", lambda: "0038_company_news_entities")
    current = client.get("/api/system/ready")
    assert current.status_code == 200
    assert current.json()["schema"] == "current"


def _production(**changes):
    values = {
        "env": "production",
        "secret_key": "c2c76f71b4e5431187098860ffdb04a3",
        "cors_origins": "https://falcon.example.com",
        "database_url": "postgresql+psycopg://falcon@db/falcon",
        **changes,
    }
    return replace(settings, **values)


@pytest.mark.parametrize("secret", ["x", "a" * 64, "replace-with-a-long-random-secret", "ci-only-secret-key-that-is-long-enough-123"])
def test_production_rejects_weak_session_secrets(secret):
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        validate_production_settings(_production(secret_key=secret))


@pytest.mark.parametrize("origins", ["*", "", "http://falcon.example.com", "https://user:pass@falcon.example.com",
                                      "https://falcon.example.com/path", "https://falcon.example.com?token=x"])
def test_production_requires_explicit_https_cors_origins(origins):
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        validate_production_settings(_production(cors_origins=origins))


def test_production_rejects_sqlite_and_accepts_bounded_configuration(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        validate_production_settings(_production(database_url="sqlite:///falcon.db"))
    validate_production_settings(_production(cors_origins="https://falcon.example.com, https://admin.example.com/"))


def test_production_requires_a_real_model_provider(monkeypatch):
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "XAI_API_KEY", "KIMI_API_KEY",
                "OPENAI_COMPATIBLE_API_KEY", "FALCON_INFERENCE_URL", "FALCON_OLLAMA_HOST"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(RuntimeError, match="real model provider"):
        validate_production_settings(_production())


def test_core_template_model_never_answers_in_production(monkeypatch):
    import importlib
    from types import SimpleNamespace
    provider_module = importlib.import_module("app.model.provider")
    runtime_module = importlib.import_module("app.model.runtime")
    production = SimpleNamespace(env="production", falcon_model_backend="auto", falcon_model_id="falcon-core")
    monkeypatch.setattr(runtime_module, "settings", production)
    monkeypatch.setattr(provider_module, "settings", production)
    monkeypatch.setattr(runtime_module.runtime, "real_backend_available", lambda: False)
    assert provider_module.FalconProvider().available() is False
    for name in ("ollama", "compat", "huggingface"):
        monkeypatch.setattr(getattr(runtime_module.runtime, name), "available", lambda: False)
    with pytest.raises(RuntimeError, match="Connect a model provider"):
        runtime_module.runtime.active_backend_name()
