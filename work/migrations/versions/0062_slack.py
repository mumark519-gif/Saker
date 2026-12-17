"""Saker in Slack: workspaces it was added to, linked Slack people and the threads it works in."""
import sqlalchemy as sa
from alembic import op

revision = "0062_slack"
down_revision = "0061_retention_days"
branch_labels = None
depends_on = None


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "slack_installs" not in tables:
        op.create_table(
            "slack_installs",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("team_id", sa.String(32), nullable=False, unique=True),
            sa.Column("team_name", sa.String(200), nullable=False),
            sa.Column("bot_user_id", sa.String(32), nullable=False),
            sa.Column("bot_token", sa.Text(), nullable=False),
            sa.Column("username", sa.String(), sa.ForeignKey("users.username"), nullable=False, index=True),
            sa.Column("project_id", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    if "slack_links" not in tables:
        op.create_table(
            "slack_links",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("team_id", sa.String(32), nullable=False, index=True),
            sa.Column("slack_user_id", sa.String(32), nullable=False),
            sa.Column("username", sa.String(), sa.ForeignKey("users.username"), nullable=False, index=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("team_id", "slack_user_id", name="uq_slack_link_user"),
        )
    if "slack_threads" not in tables:
        op.create_table(
            "slack_threads",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("team_id", sa.String(32), nullable=False, index=True),
            sa.Column("channel", sa.String(32), nullable=False),
            sa.Column("thread_ts", sa.String(32), nullable=False),
            sa.Column("job_id", sa.String(), nullable=False, index=True),
            sa.Column("username", sa.String(), nullable=False, index=True),
            sa.Column("asked_ts", sa.String(32), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("team_id", "channel", "thread_ts", name="uq_slack_thread"),
        )


def downgrade():
    op.drop_table("slack_threads")
    op.drop_table("slack_links")
    op.drop_table("slack_installs")
