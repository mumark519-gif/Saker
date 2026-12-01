from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_interactive_browser_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'interactive-browser.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    columns = {column["name"] for column in inspect(engine).get_columns("work_sessions")}
    assert {"runtime_mode", "browser_state_encrypted", "page_json", "screenshot_path"} <= columns

    command.downgrade(config, "0015_mfa_recovery_codes")
    columns = {column["name"] for column in inspect(engine).get_columns("work_sessions")}
    assert not ({"runtime_mode", "browser_state_encrypted", "page_json", "screenshot_path"} & columns)

    command.upgrade(config, "head")
    columns = {column["name"] for column in inspect(engine).get_columns("work_sessions")}
    assert {"runtime_mode", "browser_state_encrypted", "page_json", "screenshot_path"} <= columns
