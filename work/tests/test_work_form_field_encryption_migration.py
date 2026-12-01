import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def test_legacy_work_form_fields_encrypt_on_upgrade_and_restore_on_downgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'work-form-encryption.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = sa.create_engine(url)
    actions = sa.table(
        "work_actions", sa.column("id", sa.String()), sa.column("session_id", sa.String()),
        sa.column("username", sa.String()), sa.column("action_type", sa.String()),
        sa.column("status", sa.String()), sa.column("target_url", sa.String()),
        sa.column("payload_json", sa.JSON()),
    )
    try:
        command.upgrade(config, "0034_work_action_start")
        with engine.begin() as connection:
            connection.execute(sa.insert(actions).values(
                id="legacy-form", session_id="legacy-session", username="legacy-user",
                action_type="submit_form", status="awaiting_approval", target_url="https://example.com/form",
                payload_json={"method": "post", "fields": {"note": "private-marker"}},
            ))
        command.upgrade(config, "head")
        with engine.connect() as connection:
            payload = connection.execute(sa.select(actions.c.payload_json).where(actions.c.id == "legacy-form")).scalar_one()
        assert "fields" not in payload
        assert "private-marker" not in str(payload)
        assert payload["fields_encrypted"]
        command.downgrade(config, "0034_work_action_start")
        with engine.connect() as connection:
            payload = connection.execute(sa.select(actions.c.payload_json).where(actions.c.id == "legacy-form")).scalar_one()
        assert payload["fields"] == {"note": "private-marker"}
        command.upgrade(config, "head")
        with engine.connect() as connection:
            payload = connection.execute(sa.select(actions.c.payload_json).where(actions.c.id == "legacy-form")).scalar_one()
        assert "fields" not in payload
        assert "private-marker" not in str(payload)
    finally:
        engine.dispose()
