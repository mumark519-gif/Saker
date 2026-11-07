from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_finance_retry_columns_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'finance-retry.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        assert {"retry_after", "retry_count"} <= {
            column["name"] for column in inspect(engine).get_columns("agent_tasks")
        }
        command.downgrade(config, "0032_skill_installations")
        assert not {"retry_after", "retry_count"}.intersection(
            column["name"] for column in inspect(engine).get_columns("agent_tasks")
        )
        command.upgrade(config, "head")
        assert {"retry_after", "retry_count"} <= {
            column["name"] for column in inspect(engine).get_columns("agent_tasks")
        }
    finally:
        engine.dispose()
