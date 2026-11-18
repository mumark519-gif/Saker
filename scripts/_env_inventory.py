from pathlib import Path
import os

p = Path(__file__).resolve().parents[1] / ".env"
keys = {}
if p.exists():
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        keys[k.strip()] = bool(v.strip().strip('"').strip("'"))

need = [
    "DATABASE_URL",
    "ALLOW_SQLITE_DEV",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GOOGLE_API_KEY",
    "XAI_API_KEY",
    "GITHUB_CLIENT_ID",
    "GITHUB_CLIENT_SECRET",
    "BILLING_PROVIDER",
    "STRIPE_SECRET_KEY",
    "STRIPE_WEBHOOK_SECRET",
    "STRIPE_PRICE_PRO",
    "APP_SECRET_KEY",
    "SANDBOX_ENABLED",
]
print("env_file", p.exists())
for k in need:
    present = keys.get(k, False) or bool(os.getenv(k))
    print(f"{k}={'SET' if present else 'EMPTY'}")
