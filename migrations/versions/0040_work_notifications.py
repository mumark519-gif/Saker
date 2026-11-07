"""Persistent owner-scoped in-app Work notifications and preference."""
import sqlalchemy as sa
from alembic import op

revision = "0040_work_notifications"
down_revision = "0039_conversation_context"
branch_labels = None
depends_on = None


def upgrade():
    # Development create_all can create new model tables before Alembic runs.
    # Only empty, recognizable bootstrap tables may be replaced. Never discard
    # populated notifications or stamp an incompatible schema as migrated.
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    expected = {
        "notification_preferences": {"username", "work_enabled", "updated_at"},
        "notifications": {"id", "username", "event_key", "kind", "mission_id", "title", "message", "created_at", "read_at"},
    }
    existing = [name for name in expected if inspector.has_table(name)]
    if existing and connection.dialect.name == "postgresql":
        # Keep concurrent inserts from racing the emptiness check and DDL.
        connection.execute(sa.text("LOCK TABLE " + ", ".join(existing) + " IN ACCESS EXCLUSIVE MODE"))
    for name in existing:
        columns = inspector.get_columns(name)
        foreign_keys = inspector.get_foreign_keys(name)
        fields = {column["name"] for column in columns}
        current_bootstrap = name == "notifications" and fields == expected[name] | {"work_job_id"}
        recognized = fields == expected[name] or current_bootstrap
        for column in columns:
            field = column["name"]
            expected_type = sa.Integer if field == "work_enabled" else sa.DateTime if field in {"created_at", "read_at", "updated_at"} else sa.Text if field == "message" else sa.String
            recognized = recognized and isinstance(column["type"], expected_type)
            nullable = field == "read_at" or (current_bootstrap and field in {"mission_id", "work_job_id"})
            recognized = recognized and column["nullable"] == nullable
        if name == "notifications":
            recognized = recognized and any(key["column_names"] == ["username", "event_key"]
                                             for key in inspector.get_unique_constraints(name))
        recognized = recognized and inspector.get_pk_constraint(name)["constrained_columns"] == (["id"] if name == "notifications" else ["username"])
        recognized = recognized and any(key["constrained_columns"] == ["username"] and key["referred_table"] == "users"
                                        and key["referred_columns"] == ["username"] for key in foreign_keys)
        populated = connection.execute(sa.text(f"SELECT COUNT(*) FROM {name}")).scalar()
        if not recognized or populated:
            raise RuntimeError("Notification bootstrap tables are populated or unfamiliar; preserve them and reconcile the schema before migration.")
    if "notifications" in existing:
        op.drop_table("notifications")
    if "notification_preferences" in existing:
        op.drop_table("notification_preferences")
    op.create_table("notification_preferences",
        sa.Column("username", sa.String(), sa.ForeignKey("users.username"), primary_key=True),
        sa.Column("work_enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("notifications",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("username", sa.String(), sa.ForeignKey("users.username"), nullable=False),
        sa.Column("event_key", sa.String(256), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("mission_id", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("username", "event_key", name="uq_notification_owner_event"))
    op.create_index("ix_notifications_username", "notifications", ["username"])
    op.create_index("ix_notifications_created_at", "notifications", ["created_at"])


def downgrade():
    op.drop_table("notifications")
    op.drop_table("notification_preferences")
