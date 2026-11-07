import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

LEGACY_TABLE = """CREATE TABLE agent_definitions (
    id VARCHAR PRIMARY KEY, username VARCHAR NOT NULL, name VARCHAR NOT NULL,
    instructions TEXT NOT NULL, model VARCHAR, tools JSON, config JSON,
    enabled INTEGER, created_at TIMESTAMP, updated_at TIMESTAMP
)"""


@pytest.mark.parametrize("has_data", [False, True])
def test_legacy_agent_table_is_replaced_only_when_empty(tmp_path, monkeypatch, has_data):
    url = f"sqlite:///{(tmp_path / 'legacy-agent.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "0008_code_workspaces")
        with engine.begin() as connection:
            connection.execute(text(LEGACY_TABLE))
            if has_data:
                connection.execute(text("INSERT INTO agent_definitions (id, username, name, instructions) "
                                        "VALUES ('legacy-1', 'owner', 'Legacy', 'Preserve me')"))
        if has_data:
            with pytest.raises(RuntimeError, match="explicit migration review"):
                command.upgrade(config, "0009_work_and_agent_definitions")
            with engine.connect() as connection:
                assert connection.execute(text("SELECT count(*) FROM agent_definitions")).scalar() == 1
                assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0008_code_workspaces"
        else:
            command.upgrade(config, "0009_work_and_agent_definitions")
            columns = {item["name"] for item in inspect(engine).get_columns("agent_definitions")}
            assert "tools_json" in columns and "config" not in columns
            assert "work_sessions" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
