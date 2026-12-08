"""Artifacts can be shared as a page anyone with the link can open."""
import sqlalchemy as sa
from alembic import op

revision = "0052_artifact_pages"
down_revision = "0051_guardian_reports"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    columns = {c["name"] for c in inspector.get_columns("editable_artifacts")}
    if "share_token" not in columns:
        with op.batch_alter_table("editable_artifacts") as batch:
            batch.add_column(sa.Column("share_token", sa.String(64), nullable=True))
            batch.create_index("ix_editable_artifacts_share_token", ["share_token"], unique=True)


def downgrade():
    with op.batch_alter_table("editable_artifacts") as batch:
        batch.drop_index("ix_editable_artifacts_share_token")
        batch.drop_column("share_token")
