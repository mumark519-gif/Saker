from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv()



# Google AI Studio keys are often saved as GEMINI_API_KEY (or GOOGLE_GENERATIVE_AI_API_KEY). Saker reads
# GOOGLE_API_KEY everywhere, so use the other name when that's the only one set.
for _alias in ("GEMINI_API_KEY", "GOOGLE_GENERATIVE_AI_API_KEY"):
    if not os.environ.get("GOOGLE_API_KEY", "").strip() and os.environ.get(_alias, "").strip():
        os.environ["GOOGLE_API_KEY"] = os.environ[_alias].strip()

def env_bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


def env_csv(name: str) -> tuple[str, ...]:
    """Return a comma-separated environment setting as trimmed values."""
    return tuple(value.strip() for value in os.getenv(name, "").split(",") if value.strip())


def env_secret(name: str, default: str | None = None) -> str | None:
    """Read a key, secret or token. Values pasted into a dashboard often carry
    stray spaces or blank lines, which break the Authorization header."""
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip() or default


def finance_api_key() -> str | None:
    """Use the canonical credential, falling back to Saker's legacy name."""
    return env_secret("ALPHA_VANTAGE_API_KEY") or env_secret("ALPE_API_KEY")


@dataclass(frozen=True)
class FalconSettings:
    app_name: str = os.getenv("APP_NAME", "Saker")
    env: str = os.getenv("APP_ENV", "development")
    secret_key: str = env_secret("SECRET_KEY", "change-me")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./falcon.db")
    default_provider: str = os.getenv("AI_PROVIDER", "falcon")
    falcon_model_id: str = os.getenv("FALCON_MODEL_ID", "falcon-core")
    falcon_model_backend: str = os.getenv("FALCON_MODEL_BACKEND", "auto")
    falcon_inference_url: str | None = os.getenv("FALCON_INFERENCE_URL")
    falcon_inference_key: str = env_secret("FALCON_INFERENCE_KEY", "falcon")
    falcon_inference_model: str | None = os.getenv("FALCON_INFERENCE_MODEL")
    falcon_ollama_host: str = os.getenv("FALCON_OLLAMA_HOST", "http://127.0.0.1:11434")
    falcon_ollama_model: str = os.getenv("FALCON_OLLAMA_MODEL", "llama3.2")
    falcon_hf_model: str | None = os.getenv("FALCON_HF_MODEL")
    falcon_enable_cache: bool = env_bool("FALCON_ENABLE_CACHE", True)
    openai_api_key: str | None = env_secret("OPENAI_API_KEY")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-5-mini")
    anthropic_api_key: str | None = env_secret("ANTHROPIC_API_KEY")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-6")
    kimi_api_key: str | None = env_secret("KIMI_API_KEY")
    kimi_model: str = os.getenv("KIMI_MODEL", "kimi-k2")
    xai_api_key: str | None = env_secret("XAI_API_KEY")
    xai_model: str = os.getenv("XAI_MODEL", "grok-3")
    google_api_key: str | None = env_secret("GOOGLE_API_KEY")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-4-neon")
    openai_compatible_base_url: str | None = os.getenv("OPENAI_COMPATIBLE_BASE_URL")
    openai_compatible_api_key: str | None = env_secret("OPENAI_COMPATIBLE_API_KEY")
    openai_compatible_model: str | None = os.getenv("OPENAI_COMPATIBLE_MODEL")
    tavily_api_key: str | None = env_secret("TAVILY_API_KEY")
    # A cloud computer per task (E2B) so the agent can run code and make files.
    e2b_api_key: str | None = env_secret("E2B_API_KEY")
    github_token: str | None = env_secret("FALCON_GITHUB_TOKEN") or env_secret("GITHUB_TOKEN")
    github_repository: str | None = os.getenv("FALCON_GITHUB_REPOSITORY") or os.getenv("GITHUB_REPOSITORY")
    github_api_url: str = os.getenv("GITHUB_API_URL", "https://api.github.com")
    cors_origins: str = os.getenv("CORS_ORIGINS", "*")
    max_context_tokens: int = int(os.getenv("MAX_CONTEXT_TOKENS", "12000"))
    enable_autonomy: bool = env_bool("FALCON_ENABLE_AUTONOMY", True)
    require_write_approval: bool = env_bool("FALCON_REQUIRE_WRITE_APPROVAL", True)
    # Stay signed in for 30 days, renewed while you use Saker (like Claude). Sessions can be revoked in Settings.
    access_token_expire_minutes: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 30)))
    ai_max_retries: int = int(os.getenv("AI_MAX_RETRIES", "3"))
    ai_retry_delay: float = float(os.getenv("AI_RETRY_DELAY", "2.0"))
    ai_timeout: float = float(os.getenv("AI_TIMEOUT", "60.0"))
    file_storage_backend: str = os.getenv("FILE_STORAGE_BACKEND", "local")
    s3_bucket: str | None = os.getenv("FALCON_S3_BUCKET")
    s3_prefix: str = os.getenv("FALCON_S3_PREFIX", "falcon")
    aws_region: str = os.getenv("AWS_REGION", "us-east-1")
    file_storage_path: str = os.getenv("FILE_STORAGE_PATH", "data/uploads/documents")
    max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
    # Videos and audio Saker edits for people.
    max_media_upload_bytes: int = int(os.getenv("MAX_MEDIA_UPLOAD_BYTES", str(500 * 1024 * 1024)))
    smtp_host: str | None = os.getenv("SMTP_HOST")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_user: str | None = os.getenv("SMTP_USER")
    smtp_password: str | None = os.getenv("SMTP_PASSWORD")
    smtp_from: str | None = os.getenv("SMTP_FROM")
    # Resend's HTTPS API, for hosts that block outgoing SMTP (Railway Hobby). Used instead of SMTP when set.
    resend_api_key: str | None = env_secret("RESEND_API_KEY")
    public_base_url: str = os.getenv("PUBLIC_BASE_URL", "http://localhost:5173")
    # Push notifications to phones and computers (Web Push). Make a key pair once: `python scripts/vapid_keys.py`.
    vapid_public_key: str | None = os.getenv("VAPID_PUBLIC_KEY")
    vapid_private_key: str | None = env_secret("VAPID_PRIVATE_KEY")
    vapid_subject: str = os.getenv("VAPID_SUBJECT", "mailto:support@saker.llc")
    # Texts and WhatsApp messages through Twilio (Saker Care alerts, "Saker needs you", the morning brief).
    twilio_account_sid: str | None = os.getenv("TWILIO_ACCOUNT_SID")
    twilio_auth_token: str | None = env_secret("TWILIO_AUTH_TOKEN")
    twilio_sms_from: str | None = os.getenv("TWILIO_SMS_FROM")  # +15551234567 or a Messaging Service SID (MG...)
    twilio_whatsapp_from: str | None = os.getenv("TWILIO_WHATSAPP_FROM")  # +14155238886
    # WhatsApp needs an approved template outside the 24-hour window: a Content SID with {{1}} title and {{2}} message.
    twilio_whatsapp_template_sid: str | None = os.getenv("TWILIO_WHATSAPP_TEMPLATE_SID")
    oauth_callback_base_url: str = os.getenv("OAUTH_CALLBACK_BASE_URL", "http://localhost:8000")
    google_oauth_client_id: str | None = os.getenv("GOOGLE_OAUTH_CLIENT_ID")
    google_oauth_client_secret: str | None = env_secret("GOOGLE_OAUTH_CLIENT_SECRET")
    github_oauth_client_id: str | None = os.getenv("GITHUB_OAUTH_CLIENT_ID")
    github_oauth_client_secret: str | None = env_secret("GITHUB_OAUTH_CLIENT_SECRET")
    # One Saker plan covers both products and Saker Code holds the billing.
    # When both are set, Saker Work reads each person's plan from Saker Code.
    saker_billing_api_url: str | None = os.getenv("SAKER_BILLING_API_URL")
    saker_internal_token: str | None = env_secret("SAKER_INTERNAL_TOKEN")
    # Public address of Saker Code. One sign-in: people sign in here and are handed to Code.
    saker_code_public_url: str | None = os.getenv("SAKER_CODE_PUBLIC_URL")
    rate_limit_requests: int = int(os.getenv("RATE_LIMIT_REQUESTS", "600"))
    rate_limit_window_seconds: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
    rate_limit_auth_requests: int = int(os.getenv("RATE_LIMIT_AUTH_REQUESTS", "10"))
    rate_limit_redis_url: str | None = os.getenv("RATE_LIMIT_REDIS_URL")
    trusted_proxy_hops: int = int(os.getenv("TRUSTED_PROXY_HOPS", "0"))
    platform_admin_users: tuple[str, ...] = env_csv("PLATFORM_ADMIN_USERS")
    inline_task_execution: bool = env_bool(
        "FALCON_INLINE_TASK_EXECUTION", os.getenv("APP_ENV", "development") != "production"
    )
    code_execution_enabled: bool = env_bool("FALCON_CODE_EXECUTION_ENABLED", False)
    code_execution_backend: str = os.getenv("FALCON_CODE_EXECUTION_BACKEND", "docker")
    code_execution_image: str = os.getenv("FALCON_CODE_EXECUTION_IMAGE", "falcon-code-sandbox:py311")
    finance_data_provider: str = os.getenv("FINANCE_DATA_PROVIDER", "alpha_vantage")
    finance_data_timeout: float = float(os.getenv("FINANCE_DATA_TIMEOUT", "15.0"))
    # Older Falcon installations saved this credential as ALPE_API_KEY.
    # Prefer the canonical name, but keep the existing key usable without
    # copying, rotating, or exposing its value.
    alpha_vantage_api_key: str | None = finance_api_key()
    alpha_vantage_base_url: str = os.getenv("ALPHA_VANTAGE_BASE_URL", "https://www.alphavantage.co/query")
    alpha_vantage_quote_entitlement: str | None = os.getenv("ALPHA_VANTAGE_QUOTE_ENTITLEMENT")
    sec_edgar_user_agent: str | None = os.getenv("SEC_EDGAR_USER_AGENT")
    sec_edgar_base_url: str = os.getenv("SEC_EDGAR_BASE_URL", "https://data.sec.gov")


def inline_requests_allowed(configuration: FalconSettings) -> bool:
    """Only trusted tests may execute durable jobs inside an HTTP request.

    A production/development flag cannot replace the independent worker.
    Unknown or incomplete configuration fails closed.
    """
    return getattr(configuration, "env", None) == "testing" and bool(
        getattr(configuration, "inline_task_execution", False)
    )


settings = FalconSettings()


def validate_production_settings(configuration: FalconSettings) -> None:
    """Reject production configurations that cannot meet Saker's safety boundary."""
    if configuration.env != "production":
        return
    secret = configuration.secret_key.strip()
    weak_markers = ("change-me", "replace", "password", "secret-key", "ci-only")
    if (len(secret) < 32 or len(set(secret)) < 8
            or any(marker in secret.casefold() for marker in weak_markers)):
        raise RuntimeError("A strong random SECRET_KEY of at least 32 characters is required in production.")
    origins = [item.strip() for item in configuration.cors_origins.split(",") if item.strip()]
    if not origins or "*" in origins:
        raise RuntimeError("CORS_ORIGINS must contain explicit HTTPS origins in production.")
    for origin in origins:
        parsed = urlparse(origin)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or parsed.path not in {"", "/"}):
            raise RuntimeError("CORS_ORIGINS must contain explicit HTTPS origins in production.")
    if not configuration.database_url.casefold().startswith(("postgresql://", "postgresql+psycopg://")):
        raise RuntimeError("Production DATABASE_URL must use PostgreSQL.")
    model_keys = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "XAI_API_KEY", "KIMI_API_KEY",
                  "OPENAI_COMPATIBLE_API_KEY", "FALCON_INFERENCE_URL", "FALCON_OLLAMA_HOST")
    if not any(os.getenv(key, "").strip() for key in model_keys):
        raise RuntimeError("Production needs at least one real model provider, for example ANTHROPIC_API_KEY.")
