from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        protected_namespaces=("settings_",),
    )

    app_name: str = "Saker Code"
    app_env: str = "development"
    app_secret_key: str = "dev-only-change-me"
    app_base_url: str = "http://127.0.0.1:5173"
    # Public address of Saker Work. People sign in there once and are handed to Code.
    saker_work_url: str = ""
    api_base_url: str = "http://127.0.0.1:8000"
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"

    database_url: str = "postgresql+psycopg://saker:saker@127.0.0.1:5432/saker"
    # When true and Postgres is unreachable, development falls back to SQLite (never in production).
    allow_sqlite_dev: bool = True
    redis_url: str = "redis://127.0.0.1:6379/0"

    workspace_root: str = "data/workspaces"
    sandbox_enabled: bool = True
    sandbox_image: str = "saker-sandbox:local"
    sandbox_timeout_seconds: int = 60
    sandbox_memory: str = "512m"
    sandbox_cpus: str = "1"
    sandbox_pids_limit: int = 128
    sandbox_network: str = "none"
    fleet_idle_ttl_seconds: int = 1800
    fleet_max_per_user: int = 2

    # MCP tool servers. Stdio servers run as processes on this host: "off" (production default),
    # "allowlist" (only the exact commands in MCP_STDIO_ALLOWLIST, separated by ";") or "open" (dev default).
    mcp_stdio_mode: str = ""
    mcp_stdio_allowlist: str = ""
    mcp_stdio_cpu_seconds: int = 120
    mcp_stdio_memory_mb: int = 0  # 0 = no address-space cap (Node reserves a lot of virtual memory)
    # Remote servers on private/loopback addresses are refused in production unless this is true.
    mcp_allow_private_urls: bool = False
    mcp_max_servers_per_user: int = 20
    mcp_max_response_bytes: int = 4_000_000

    artifacts_root: str = "data/artifacts"
    worker_lease_seconds: int = 60
    worker_heartbeat_seconds: int = 15
    worker_max_attempts: int = 3
    cloud_execution_enabled: bool = True

    openai_api_key: str = ""
    anthropic_api_key: str = ""
    google_api_key: str = ""
    xai_api_key: str = ""

    github_client_id: str = ""
    github_client_secret: str = ""
    github_redirect_uri: str = "http://127.0.0.1:8000/api/github/callback"
    github_webhook_secret: str = ""

    # "paddle" to sell plans (Paddle is the merchant of record), "none" to turn checkout off.
    billing_provider: str = "none"
    paddle_environment: str = "production"  # or "sandbox" for testing
    paddle_api_key: str = ""
    paddle_client_token: str = ""  # public token for Paddle.js on the /checkout page
    paddle_webhook_secret: str = ""
    paddle_price_key: str = ""
    paddle_price_key_yearly: str = ""
    paddle_price_pro: str = ""
    paddle_price_pro_yearly: str = ""
    paddle_price_max: str = ""
    paddle_price_max_yearly: str = ""
    paddle_price_team: str = ""
    paddle_price_team_yearly: str = ""
    # Shared secret that lets Saker Work read a user's Saker plan. Empty disables the endpoint.
    saker_internal_token: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@saker.local"

    log_level: str = "INFO"
    sentry_dsn: str = ""
    node_dap_command: str = ""
    model_fallback_ids: str = ""
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    oidc_redirect_uri: str = ""
    scim_bearer_token: str = ""

    def validate_production(self) -> list[str]:
        if not self.is_production:
            return []
        errors: list[str] = []
        if not self.app_secret_key or self.app_secret_key == "dev-only-change-me":
            errors.append("APP_SECRET_KEY must be unique and secret in production")
        if self.database_url.startswith("sqlite"):
            errors.append("SQLite is forbidden in production")
        if not self.database_url.startswith(("postgresql://", "postgresql+psycopg://")):
            errors.append("DATABASE_URL must use PostgreSQL in production")
        if not self.cookie_secure:
            errors.append("COOKIE_SECURE=true is required in production")
        if self.allow_sqlite_dev:
            # This setting is a safety net, not a substitute for DATABASE_URL validation.
            pass
        return errors

    session_ttl_hours: int = 24 * 14
    rate_limit_auth_per_minute: int = 30
    rate_limit_ai_per_minute: int = 60

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        # The desktop app's webview origins (macOS/Linux and Windows). It authenticates with a
        # bearer token, never cookies, so allowing these origins exposes no cookie session.
        return origins + [o for o in ("tauri://localhost", "http://tauri.localhost", "https://tauri.localhost")
                          if o not in origins]

    @property
    def workspace_path(self) -> Path:
        path = Path(self.workspace_root)
        if not path.is_absolute():
            path = ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
