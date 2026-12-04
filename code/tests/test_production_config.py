"""Production refuses to start with unsafe or incomplete settings."""
from app.config import Settings

GOOD = dict(
    app_env="production", app_secret_key="x" * 64, database_url="postgresql+psycopg://u:p@h:5432/d",
    cookie_secure=True, app_base_url="https://code.example.com", api_base_url="https://code.example.com",
    anthropic_api_key="k", saker_internal_token="t" * 64, billing_provider="none", mcp_stdio_mode="",
)


def test_good_production_settings_pass():
    assert Settings(**GOOD).validate_production() == []


def test_each_unsafe_setting_is_caught():
    cases = {
        "app_secret_key": "short",
        "database_url": "sqlite:///x.db",
        "cookie_secure": False,
        "api_base_url": "http://code.example.com",
        "anthropic_api_key": "",
        "saker_internal_token": "short",
        "billing_provider": "stripe",
        "mcp_stdio_mode": "open",
    }
    for key, value in cases.items():
        errors = Settings(**{**GOOD, key: value}).validate_production()
        assert errors, key


def test_paddle_needs_its_keys_and_a_price():
    errors = Settings(**{**GOOD, "billing_provider": "paddle"}).validate_production()
    assert any("PADDLE_API_KEY" in e for e in errors) and any("PADDLE_PRICE" in e for e in errors)
    ok = Settings(**{**GOOD, "billing_provider": "paddle", "paddle_api_key": "a", "paddle_webhook_secret": "b",
                     "paddle_client_token": "c", "paddle_price_pro": "pri_1"}).validate_production()
    assert ok == []
