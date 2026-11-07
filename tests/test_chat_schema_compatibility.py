from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import OperationalError


def test_legacy_conversation_citations_upgrade_preserves_messages(monkeypatch):
    import app.database as database
    import app.models  # noqa: F401

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE conversations (id INTEGER PRIMARY KEY, username VARCHAR, chat_id INTEGER, role VARCHAR, message VARCHAR, created_at TIMESTAMP)"))
        connection.execute(text("INSERT INTO conversations (id, username, chat_id, role, message) VALUES (1, 'qa', 1, 'assistant', 'Existing answer without source metadata')"))
    monkeypatch.setattr(database, "engine", engine)
    try:
        database.ensure_schema()
        database.ensure_schema()
        assert "sources_json" in {column["name"] for column in inspect(engine).get_columns("conversations")}
        with engine.connect() as connection:
            assert connection.execute(text("SELECT message, sources_json FROM conversations WHERE id = 1")).one() == (
                "Existing answer without source metadata", None,
            )
    finally:
        engine.dispose()


def test_legacy_chat_context_upgrade_preserves_rows(monkeypatch):
    import app.database as database
    import app.models  # noqa: F401 -- Register metadata before schema bootstrap.

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE chats (id INTEGER PRIMARY KEY, username VARCHAR, title VARCHAR, project_id VARCHAR, created_at TIMESTAMP)"))
        connection.execute(text("INSERT INTO chats (id, username, title) VALUES (1, 'qa', 'Existing conversation')"))
    monkeypatch.setattr(database, "engine", engine)
    try:
        database.ensure_schema()
        database.ensure_schema()  # A repeated startup must be harmless.
        assert "context_json" in {column["name"] for column in inspect(engine).get_columns("chats")}
        with engine.connect() as connection:
            assert connection.execute(text("SELECT title, context_json FROM chats WHERE id = 1")).one() == ("Existing conversation", "{}")
    finally:
        engine.dispose()


@pytest.mark.parametrize("environment", ["production", "staging", "unknown"])
def test_schema_bootstrap_cannot_mutate_nonlocal_environment(monkeypatch, environment):
    import app.database as database

    def forbidden(*args, **kwargs):
        pytest.fail("Nonlocal bootstrap must reject before issuing schema SQL")

    monkeypatch.setattr(database, "settings", SimpleNamespace(APP_ENV=environment))
    monkeypatch.setattr(database.Base.metadata, "create_all", forbidden)
    with pytest.raises(RuntimeError, match="use Alembic migrations"):
        database.ensure_schema()


def test_schema_bootstrap_surfaces_failed_alter_without_losing_existing_rows(monkeypatch):
    import app.database as database

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE chats (id INTEGER PRIMARY KEY, username VARCHAR, title VARCHAR, project_id VARCHAR, created_at TIMESTAMP)"))
        connection.execute(text("INSERT INTO chats (id, username, title) VALUES (1, 'qa', 'Preserve this row')"))

    def reject_alter(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith('ALTER TABLE "chats"'):
            raise OperationalError(statement, parameters, RuntimeError("simulated bootstrap failure"))

    event.listen(engine, "before_cursor_execute", reject_alter)
    monkeypatch.setattr(database, "engine", engine)
    try:
        with pytest.raises(OperationalError, match="simulated bootstrap failure"):
            database.ensure_schema()
        assert "context_json" not in {column["name"] for column in inspect(engine).get_columns("chats")}
        with engine.connect() as connection:
            assert connection.execute(text("SELECT title FROM chats WHERE id = 1")).scalar_one() == "Preserve this row"
    finally:
        engine.dispose()


def test_schema_bootstrap_accepts_observed_column_after_alter_error(monkeypatch):
    import app.database as database

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE chats (id INTEGER PRIMARY KEY, username VARCHAR, title VARCHAR, project_id VARCHAR, created_at TIMESTAMP)"))
        connection.execute(text("INSERT INTO chats (id, username, title) VALUES (1, 'qa', 'Retain concurrent outcome')"))

    # Model the recovery condition: ALTER reports an error, but a fresh read
    # observes the column. This is not a production concurrency acceptance test.
    reported = False

    def report_after_column_added(connection, cursor, statement, parameters, context, executemany):
        nonlocal reported
        if statement.startswith('ALTER TABLE "chats"') and not reported:
            reported = True
            raise OperationalError(statement, parameters, RuntimeError("simulated concurrent column"))

    event.listen(engine, "after_cursor_execute", report_after_column_added)
    monkeypatch.setattr(database, "engine", engine)
    try:
        database.ensure_schema()
        database.ensure_schema()
        assert reported
        assert "context_json" in {column["name"] for column in inspect(engine).get_columns("chats")}
        with engine.connect() as connection:
            assert connection.execute(text("SELECT title, context_json FROM chats WHERE id = 1")).one() == (
                "Retain concurrent outcome", "{}",
            )
    finally:
        engine.dispose()
