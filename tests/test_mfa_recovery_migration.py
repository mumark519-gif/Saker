from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_mfa_recovery_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'mfa-recovery.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    try:
        columns = {item["name"] for item in inspect(engine).get_columns("mfa_recovery_codes")}
        assert {"username", "code_hash", "used", "used_at"} <= columns
        command.downgrade(config, "0014_work_core")
        assert "mfa_recovery_codes" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        assert "mfa_recovery_codes" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
