from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_finance_monitoring_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    try:
        names = {"finance_watchlists", "finance_watchlist_items", "finance_alerts", "finance_alert_events"}
        assert names <= set(inspect(engine).get_table_names())
        assert "finance_calculation_records" in inspect(engine).get_table_names()
        assert any(constraint["column_names"] == ["watchlist_id", "symbol", "asset_type"]
                   for constraint in inspect(engine).get_unique_constraints("finance_watchlist_items"))
        command.downgrade(config, "0006_automation_approvals")
        assert not names.intersection(inspect(engine).get_table_names())
        command.upgrade(config, "head")
        assert names <= set(inspect(engine).get_table_names())
        assert "finance_calculation_records" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
