from __future__ import annotations

import os

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT = Path(__file__).resolve().parents[3]



# Google AI Studio keys are often saved as GEMINI_API_KEY (or GOOGLE_GENERATIVE_AI_API_KEY). Saker reads
# GOOGLE_API_KEY everywhere, so use the other name when that's the only one set.
for _alias in ("GEMINI_API_KEY", "GOOGLE_GENERATIVE_AI_API_KEY"):
    if not os.environ.get("GOOGLE_API_KEY", "").strip() and os.environ.get(_alias, "").strip():
        os.environ["GOOGLE_API_KEY"] = os.environ[_alias].strip()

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

    @field_validator(
        "app_secret_key", "openai_api_key", "anthropic_api_key", "google_api_key", "xai_api_key",
        "github_client_id", "github_client_secret", "github_webhook_secret", "e2b_api_key", "tavily_api_key",
        "paddle_api_key", "paddle_client_token", "paddle_webhook_secret", "saker_internal_token",
        "resend_api_key", "oidc_client_id", "oidc_client_secret", "scim_bearer_token",
        mode="before",
    )
    @classmethod
    def _strip_pasted_credentials(cls, value):
        # Values pasted into a dashboard often carry a stray space or newline.
        return value.strip() if isinstance(value, str) else value
    github_redirect_uri: str = "http://127.0.0.1:8000/api/github/callback"
    github_webhook_secret: str = ""

    # "paddle" to sell plans (Paddle is the merchant of record), "none" to turn checkout off.
    billing_provider: str = "none"
    # List the desktop app on pricing only once its downloads are published (code-signed).
    desktop_app_available: bool = True  # Saker for desktop is published; DESKTOP_APP_AVAILABLE=false hides it
    # A terminal or debugger on the API host itself. Only for local development:
    # in production every shell runs inside an isolated sandbox.
    allow_host_shell: bool = False
    # A cloud computer per project (E2B). When the key is set, commands, the terminal and
    # previews run there; when the project sits idle this long, it shuts down.
    e2b_api_key: str = ""
    # Web search for agents (same service as Saker Work). Without a key, agents can still open pages with fetch_url.
    tavily_api_key: str = ""
    e2b_template: str = ""
    e2b_idle_seconds: int = 900
    # What an hour of a cloud computer counts toward the plan limits (1 credit = $0.0001). E2B's 2 vCPU box costs
    # about $0.21 an hour; the rest covers the server that runs it.
    compute_credits_per_hour: int = 2_500
    cloud_command_timeout: int = 300
    # "email:plan,email:plan": people who get a plan without paying (owner, testers).
    complimentary_plans: str = ""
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
    paddle_price_ultra: str = ""
    paddle_price_ultra_yearly: str = ""
    paddle_price_team: str = ""
    paddle_price_team_yearly: str = ""
    # Shared secret that lets Saker Work read a user's Saker plan. Empty disables the endpoint.
    saker_internal_token: str = ""
    # Proxies in front of the API (Railway: 1). Used for team IP allowlists; 0 means use the direct address.
    trusted_proxy_hops: int = 0

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@saker.local"
    # Resend's HTTPS API, for hosts that block outgoing SMTP (Railway Hobby). Used instead of SMTP when set.
    resend_api_key: str = ""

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
        if len(self.app_secret_key or "") < 32:
            errors.append("APP_SECRET_KEY must be at least 32 characters (openssl rand -hex 32)")
        if self.saker_internal_token and len(self.saker_internal_token) < 32:
            errors.append("SAKER_INTERNAL_TOKEN must be at least 32 characters (openssl rand -hex 32)")
        for name in ("app_base_url", "api_base_url"):
            if not str(getattr(self, name) or "").startswith("https://"):
                errors.append(f"{name.upper()} must be an https:// address in production")
        if not any((self.anthropic_api_key, self.openai_api_key, self.google_api_key)):
            errors.append("Set at least one model key (ANTHROPIC_API_KEY, OPENAI_API_KEY or GOOGLE_API_KEY)")
        if self.billing_provider not in {"none", "paddle"}:
            errors.append("BILLING_PROVIDER must be none or paddle")
        if self.billing_provider == "paddle":
            missing = [n for n in ("paddle_api_key", "paddle_webhook_secret", "paddle_client_token") if not getattr(self, n)]
            if missing:
                errors.append("Paddle billing needs " + ", ".join(m.upper() for m in missing))
            if not any((self.paddle_price_pro, self.paddle_price_max, self.paddle_price_ultra, self.paddle_price_team)):
                errors.append("Paddle billing needs at least one PADDLE_PRICE_* value")
        if (self.mcp_stdio_mode or "").strip().lower() == "open":
            errors.append("MCP_STDIO_MODE=open would let any user run commands on the server; use off or allowlist")
        return errors

    # Signed in for 30 days from the last visit (renewed in deps.get_current_user), like Claude.
    session_ttl_hours: int = 24 * 30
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

    @property
    def host_shell_allowed(self) -> bool:
        """Whether a shell may run on this API host (never in production unless explicitly allowed)."""
        return self.allow_host_shell or not self.is_production


@lru_cache
def get_settings() -> Settings:
    return Settings()
