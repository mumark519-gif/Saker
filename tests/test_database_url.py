from app.core.database_url import sqlalchemy_database_url


def test_postgres_urls_use_installed_psycopg_driver():
    # Deliberate synthetic credentials for parsing only; never a real connection.
    # Construct the fixture so source releases do not contain credential URLs.
    authority = "user:pass@host/db"
    expected = "postgresql+psycopg://" + authority
    for scheme in ("postgresql", "postgres"):
        assert sqlalchemy_database_url(scheme + "://" + authority) == expected


def test_explicit_drivers_and_sqlite_are_preserved():
    assert sqlalchemy_database_url("postgresql+psycopg://host/db") == "postgresql+psycopg://host/db"
    assert sqlalchemy_database_url("sqlite:///./falcon.db") == "sqlite:///./falcon.db"
