"""Verify fresh Alembic installations satisfy the application's ORM schema."""

import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Column, UniqueConstraint, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.models import Base, User


def test_fresh_alembic_head_has_application_schema(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'fresh-head.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(url)
    try:
        database = inspect(engine)
        with engine.connect() as connection:
            migration_context = MigrationContext.configure(connection)
        tables = set(database.get_table_names())
        failures = []
        for table in Base.metadata.sorted_tables:
            if table.name not in tables:
                failures.append(f"missing table: {table.name}")
                continue
            columns = {column["name"]: column for column in database.get_columns(table.name)}
            for column in table.columns:
                if column.name not in columns:
                    failures.append(f"missing column: {table.name}.{column.name}")
                    continue
                actual = columns[column.name]
                if actual["nullable"] != column.nullable:
                    failures.append(f"mismatched nullability: {table.name}.{column.name}")
                if migration_context.impl.compare_type(Column(column.name, actual["type"]), column):
                    failures.append(f"mismatched type: {table.name}.{column.name}")
            indexes = {index["name"]: index for index in database.get_indexes(table.name)}
            for index in table.indexes:
                actual = indexes.get(index.name)
                expected_columns = [column.name for column in index.columns]
                if actual is None or actual["column_names"] != expected_columns or bool(actual["unique"]) != bool(index.unique):
                    failures.append(f"missing or mismatched index: {table.name}.{index.name}")
            primary_key = database.get_pk_constraint(table.name)["constrained_columns"]
            if primary_key != [column.name for column in table.primary_key.columns]:
                failures.append(f"mismatched primary key: {table.name}")
            unique_columns = {
                tuple(constraint["column_names"])
                for constraint in database.get_unique_constraints(table.name)
            } | {tuple(index["column_names"]) for index in indexes.values() if index["unique"]}
            for constraint in table.constraints:
                if isinstance(constraint, UniqueConstraint) and tuple(column.name for column in constraint.columns) not in unique_columns:
                    failures.append(f"missing uniqueness constraint: {table.name}.{constraint.name}")
            foreign_keys = {
                (tuple(key["constrained_columns"]), key["referred_table"], tuple(key["referred_columns"]),
                 (key.get("options", {}).get("ondelete") or "NO ACTION").upper())
                for key in database.get_foreign_keys(table.name)
            }
            for constraint in table.foreign_key_constraints:
                expected = (
                    tuple(element.parent.name for element in constraint.elements),
                    constraint.referred_table.name,
                    tuple(element.column.name for element in constraint.elements),
                    (constraint.ondelete or "NO ACTION").upper(),
                )
                if expected not in foreign_keys:
                    failures.append(f"missing foreign key: {table.name}.{expected}")
        assert not failures, "\n".join(failures)
    finally:
        engine.dispose()


def test_schema_alignment_preserves_rows_and_rejects_orphans(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'upgrade-head.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0042_work_retry_schedule")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO chats (id, username, title, project_id) VALUES (1, 'owner', 'Preserve', 'missing')"))
            connection.execute(text("INSERT INTO conversations (id, username, chat_id, role, message) VALUES (1, 'owner', 1, 'user', 'Preserve linked message')"))
        with pytest.raises(RuntimeError, match="operator reconciliation"):
            command.upgrade(config, "head")
        with engine.begin() as connection:
            assert connection.execute(text("SELECT title FROM chats WHERE id=1")).scalar() == "Preserve"
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0042_work_retry_schedule"
            connection.execute(text("INSERT INTO projects (id, username, name, context_json) VALUES ('missing', 'owner', 'Recovered', '{}')"))
        command.upgrade(config, "head")
        command.downgrade(config, "0042_work_retry_schedule")
        command.upgrade(config, "head")
        with engine.connect() as connection:
            assert connection.execute(text("SELECT title, project_id FROM chats WHERE id=1")).one() == ("Preserve", "missing")
            assert connection.execute(text("SELECT chat_id, message FROM conversations WHERE id=1")).one() == (1, "Preserve linked message")
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
            with pytest.raises(IntegrityError):
                connection.execute(text("INSERT INTO chats (id, username, title, project_id) VALUES (2, 'owner', 'Invalid', 'absent')"))
    finally:
        engine.dispose()


@pytest.mark.parametrize("missing", ["username", "password"])
def test_orm_schema_rejects_incomplete_account_identity(db_session, missing):
    fields = {"username": "schema-owner", "password": "test-only-noncredential-hash"}
    fields[missing] = None
    db_session.add(User(**fields))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
    assert db_session.query(User).count() == 0
