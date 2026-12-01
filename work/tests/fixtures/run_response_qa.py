"""Run an isolated, credential-free API for response browser acceptance tests."""
import faulthandler
import os
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QA_ROOT = ROOT / ".scratch" / "response-qa"
QA_ROOT.mkdir(parents=True, exist_ok=True)
os.environ.update({
    "PYTHON_DOTENV_DISABLED": "1",
    "APP_ENV": "testing",
    "DATABASE_URL": "sqlite:///" + (QA_ROOT / "falcon.db").as_posix(),
    "SECRET_KEY": "falcon-local-response-qa-only-secret",
    "AI_PROVIDER": "falcon",
    "FALCON_MODEL_BACKEND": "core",
    "FALCON_INLINE_TASK_EXECUTION": "0",
    "FALCON_ENABLE_AUTONOMY": "0",
    "FILE_STORAGE_BACKEND": "local",
    "FILE_STORAGE_PATH": (QA_ROOT / "uploads").as_posix(),
    "RATE_LIMIT_REDIS_URL": "",
})
for setting in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "KIMI_API_KEY", "XAI_API_KEY",
                "OPENAI_COMPATIBLE_API_KEY", "ALPHA_VANTAGE_API_KEY", "ALPE_API_KEY", "TAVILY_API_KEY",
                "STRIPE_SECRET_KEY", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM",
                "GITHUB_TOKEN", "FALCON_GITHUB_TOKEN"):
    os.environ[setting] = ""
sys.path.insert(0, str(ROOT))
# A slow import or schema setup must leave actionable diagnostics before the
# browser harness's readiness deadline. This runner never uses real credentials.
faulthandler.enable()
faulthandler.dump_traceback_later(45, repeat=True)
print("Response QA: preparing isolated database fixture", flush=True)
runpy.run_path(str(ROOT / "tests" / "fixtures" / "seed_response_qa.py"))
print("Response QA: fixture ready; loading API", flush=True)

if __name__ == "__main__":
    import uvicorn

    from app.main import app

    faulthandler.cancel_dump_traceback_later()
    uvicorn.run(app, host="127.0.0.1", port=8014)
