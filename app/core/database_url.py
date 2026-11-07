"""Normalize configured database URLs to Falcon's supported SQLAlchemy drivers."""


def sqlalchemy_database_url(url: str) -> str:
    """Use psycopg 3 for unqualified PostgreSQL URLs; preserve explicit drivers."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url
