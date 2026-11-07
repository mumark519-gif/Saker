from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import settings
from app.core.database_url import sqlalchemy_database_url

if not settings.DATABASE_URL:
    raise ValueError(
        "DATABASE_URL is not configured."
    )

# Falcon ships with psycopg 3. SQLAlchemy otherwise defaults a plain
# postgresql:// URL to the legacy psycopg2 driver, which makes local/production
# startup fail even though the supported PostgreSQL driver is installed.
_database_url = sqlalchemy_database_url(settings.DATABASE_URL)


if _database_url.startswith("sqlite"):
    _connect_args = {"check_same_thread": False, "timeout": 30}
elif "+psycopg" in _database_url or _database_url.startswith("postgresql"):
    # Fail fast when PostgreSQL is misconfigured or unreachable so local
    # development does not hang indefinitely on first connect/create_all.
    _connect_args = {"connect_timeout": 5}
else:
    _connect_args = {}

engine = create_engine(
    _database_url,
    connect_args=_connect_args,
    pool_pre_ping=True,
    pool_timeout=10,
)

if _database_url.startswith("sqlite") and ":memory:" not in _database_url:
    # Work runner heartbeats use a separate connection while the foreground
    # session reads job evidence. WAL permits those reads and writes to coexist.
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


Base = declarative_base()


def get_db():
    db = SessionLocal()

    try:
        yield db

    finally:
        db.close()

def ensure_schema() -> None:
    """Development/test compatibility bootstrap for older local databases.

    Production schema changes must run through Alembic. This compatibility
    helper never drops or rewrites local rows and is not a migration engine.
    """
    if settings.APP_ENV not in {"development", "testing"}:
        raise RuntimeError("Schema bootstrap is development/test-only; use Alembic migrations.")
    from sqlalchemy import inspect, text
    from sqlalchemy.exc import SQLAlchemyError

    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)

    expected = {
        "memories": {
            "category": "VARCHAR",
            "importance": "INTEGER",
            "confidence": "INTEGER",
            "access_count": "INTEGER",
            "created_at": "TIMESTAMP",
            "updated_at": "TIMESTAMP",
        },
        "users": {"email": "VARCHAR", "email_verified": "INTEGER", "mfa_required": "INTEGER"},
        "chats": {"title": "VARCHAR", "created_at": "TIMESTAMP", "project_id": "VARCHAR", "context_json": "JSON NOT NULL DEFAULT '{}'"},
        "conversations": {"sources_json": "JSON"},
    }

    dialect = engine.dialect.name
    for table, columns in expected.items():
        if table not in inspector.get_table_names():
            continue
        existing = {c["name"] for c in inspector.get_columns(table)}
        for name, sql_type in columns.items():
            if name in existing:
                continue
            if dialect == "postgresql":
                statement = f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{name}" {sql_type}'
            else:
                statement = f'ALTER TABLE "{table}" ADD COLUMN "{name}" {sql_type}'
            try:
                with engine.begin() as conn:
                    conn.execute(text(statement))
            except SQLAlchemyError:
                # Another local bootstrap may have added the column between
                # inspection and ALTER. Suppress only that observed outcome;
                # permission, syntax and storage failures must remain visible.
                observed_columns = {column["name"] for column in inspect(engine).get_columns(table)}
                if name not in observed_columns:
                    raise
