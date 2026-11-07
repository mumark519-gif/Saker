from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_research_run_upgrade_downgrade_and_reupgrade(tmp_path: Path, monkeypatch):
    database_path = tmp_path / "research-migration.db"
    url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")

    command.upgrade(config, "head")
    engine = create_engine(url)
    try:
        assert "research_runs" in inspect(engine).get_table_names()

        command.downgrade(config, "0009_work_and_agent_definitions")
        assert "research_runs" not in inspect(engine).get_table_names()

        command.upgrade(config, "head")
        columns = {item["name"] for item in inspect(engine).get_columns("research_runs")}
        assert {"evidence_json", "report_markdown", "progress", "project_id"} <= columns
    finally:
        engine.dispose()
