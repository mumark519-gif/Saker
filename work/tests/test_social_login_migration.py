from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_social_login_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'social-login.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    try:
        assert {"social_identities", "oauth_login_states"} <= set(inspect(engine).get_table_names())
        assert "link_username" in {column["name"] for column in inspect(engine).get_columns("oauth_login_states")}
        command.downgrade(config, "0016_interactive_browser")
        assert "social_identities" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        assert "oauth_login_states" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
