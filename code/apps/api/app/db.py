from __future__ import annotations

import logging
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import ROOT, get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def _resolve_database_url() -> tuple[str, bool]:
    """Return (url, using_sqlite_fallback). Never silently fall back in production."""
    settings = get_settings()
    url = settings.database_url
    if url.startswith("sqlite"):
        return url, True
    if settings.is_production or not settings.allow_sqlite_dev:
        return url, False
    # Probe Postgres; on failure use explicit SQLite for local development only.
    try:
        probe = create_engine(url, pool_pre_ping=True)
        with probe.connect() as conn:
            conn.execute(text("SELECT 1"))
        probe.dispose()
        return url, False
    except Exception as exc:  # noqa: BLE001
        sqlite_path = ROOT / "data" / "saker_dev.db"
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        fallback = f"sqlite:///{sqlite_path.as_posix()}"
        logger.warning(
            "Postgres unreachable (%s); ALLOW_SQLITE_DEV=true — using %s. "
            "Fix DATABASE_URL / docker compose for production-like runs.",
            exc,
            fallback,
        )
        return fallback, True


_DATABASE_URL, USING_SQLITE_FALLBACK = _resolve_database_url()
_connect_args = {"check_same_thread": False} if _DATABASE_URL.startswith("sqlite") else {}
# hide_parameters keeps query values (emails, password hashes, tokens) out of error messages and logs when a
# statement fails. Local SQLite development keeps them, since they help there and hold no real data.
engine = create_engine(
    _DATABASE_URL,
    pool_pre_ping=True,
    connect_args=_connect_args,
    hide_parameters=not _DATABASE_URL.startswith("sqlite"),
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
