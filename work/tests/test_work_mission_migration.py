from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_mission_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'mission-migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        assert {"work_missions", "work_mission_runs"} <= set(inspect(engine).get_table_names())
        assert {"schedule_cron", "next_run_at", "last_run_at"} <= {
            column["name"] for column in inspect(engine).get_columns("work_missions")
        }
        command.downgrade(config, "0022_finance_calculation_records")
        assert not {"work_missions", "work_mission_runs"}.intersection(inspect(engine).get_table_names())
        command.upgrade(config, "head")
        assert {"work_missions", "work_mission_runs"} <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
