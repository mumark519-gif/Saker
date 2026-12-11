"""Comments on artifacts."""
import sqlalchemy as sa
from alembic import op

revision = "0055_artifact_comments"
down_revision = "0054_push_subscriptions"
branch_labels = None
depends_on = None


def upgrade():
    if "artifact_comments" in set(sa.inspect(op.get_bind()).get_table_names()):
        return
    op.create_table(
        "artifact_comments",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("artifact_id", sa.String(), sa.ForeignKey("editable_artifacts.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("username", sa.String(), nullable=False, index=True),
        sa.Column("parent_id", sa.String(32), nullable=True, index=True),
        sa.Column("author", sa.String(16), nullable=False, server_default="person"),
        sa.Column("quote", sa.Text(), nullable=False, server_default=""),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=True),
        sa.Column("resolved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("job_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("artifact_comments")
