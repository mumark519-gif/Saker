"""Print whether DATABASE_URL matches local compose (no secrets)."""
from pathlib import Path
from urllib.parse import urlparse

p = Path(__file__).resolve().parents[1] / ".env"
raw = ""
for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
    if line.startswith("DATABASE_URL="):
        raw = line.split("=", 1)[1].strip().strip('"').strip("'")
        break
if not raw:
    print("DATABASE_URL=MISSING")
    raise SystemExit(0)
# Normalize SQLAlchemy scheme for parsing
u = urlparse(raw.replace("postgresql+psycopg://", "postgresql://").replace("postgresql+psycopg2://", "postgresql://"))
print(f"db_user={u.username or 'EMPTY'}")
print(f"db_host={u.hostname or 'EMPTY'}")
print(f"db_port={u.port or 'EMPTY'}")
print(f"db_name={(u.path or '/').lstrip('/') or 'EMPTY'}")
print(f"matches_compose={u.username == 'kernel' and u.hostname in {'127.0.0.1', 'localhost'} and (u.path or '').lstrip('/') == 'kernel'}")
