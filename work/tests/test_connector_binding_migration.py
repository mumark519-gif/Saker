"""Approval binding upgrades preserve history and forbid unsafe rollback."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_connector_binding_migration_preserves_unbound_history_and_guards_downgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'connector-binding.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0043_schema_contract")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO connector_actions (id, username, connector_id, operation, status, parameters_json) "
                "VALUES ('preserved', 'owner', 'github', 'create_issue', 'pending_approval', '{}')"
            ))
        command.upgrade(config, "head")
        columns = {column["name"]: column for column in inspect(engine).get_columns("connector_actions")}
        assert columns["connection_binding"]["nullable"] is True
        with engine.connect() as connection:
            assert connection.execute(text(
                "SELECT status, connection_binding FROM connector_actions WHERE id='preserved'"
            )).one() == ("pending_approval", None)
        with pytest.raises(RuntimeError, match="Unfinished connector actions"):
            command.downgrade(config, "0043_schema_contract")
        with engine.begin() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0044_connector_binding"
            connection.execute(text("UPDATE connector_actions SET status='failed' WHERE id='preserved'"))
        command.downgrade(config, "0043_schema_contract")
        assert "connection_binding" not in {column["name"] for column in inspect(engine).get_columns("connector_actions")}
        command.upgrade(config, "head")
        with engine.connect() as connection:
            assert connection.execute(text(
                "SELECT username, status, connection_binding FROM connector_actions WHERE id='preserved'"
            )).one() == ("owner", "failed", None)
    finally:
        engine.dispose()
