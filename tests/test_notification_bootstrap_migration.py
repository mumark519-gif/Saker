import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.models import Notification, NotificationPreference


@pytest.mark.parametrize('state', ['empty', 'populated', 'unfamiliar'])
def test_notification_migration_only_replaces_empty_known_bootstrap_tables(tmp_path, monkeypatch, state):
    url = f"sqlite:///{tmp_path / 'notification-bootstrap.db'}"
    monkeypatch.setenv('DATABASE_URL', url)
    cfg = Config('alembic.ini')
    cfg.set_main_option('sqlalchemy.url', url)
    command.upgrade(cfg, '0039_conversation_context')
    engine = create_engine(url)
    NotificationPreference.__table__.create(engine)
    Notification.__table__.create(engine)
    with engine.begin() as connection:
        if state == 'populated':
            connection.execute(text("INSERT INTO notifications (id, username, event_key, kind, mission_id, title, message, created_at) VALUES ('saved','owner','event','work','mission','Saved','Retain this','2026-10-04')"))
        if state == 'unfamiliar':
            connection.execute(text('ALTER TABLE notifications ADD COLUMN unfamiliar TEXT'))
    if state == 'empty':
        command.upgrade(cfg, '0040_work_notifications')
        columns = {column['name']:column for column in inspect(engine).get_columns('notification_preferences')}
        assert columns['work_enabled']['default'] is not None
    else:
        with pytest.raises(RuntimeError, match='populated or unfamiliar'):
            command.upgrade(cfg, '0040_work_notifications')
        assert inspect(engine).has_table('notification_preferences')
        with engine.connect() as connection:
            assert connection.execute(text('SELECT COUNT(*) FROM notifications')).scalar() == (1 if state == 'populated' else 0)
            assert connection.execute(text('SELECT version_num FROM alembic_version')).scalar() == '0039_conversation_context'
    engine.dispose()
