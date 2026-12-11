"""Saved data for page artifacts (window.saker.storage)."""
import sqlalchemy as sa
from alembic import op

revision = "0056_page_data"
down_revision = "0055_artifact_comments"
branch_labels = None
depends_on = None


def upgrade():
    if "page_data" in set(sa.inspect(op.get_bind()).get_table_names()):
        return
    op.create_table(
        "page_data",
        sa.Column("artifact_id", sa.String(), sa.ForeignKey("editable_artifacts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("key", sa.String(200), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("page_data")
