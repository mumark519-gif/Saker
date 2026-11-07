"""Bind an OAuth authorization to the Falcon account requesting a link."""

import sqlalchemy as sa
from alembic import op

revision = "0019_social_identity_link"
down_revision = "0018_work_kernel_v1"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("oauth_login_states") as batch:
        batch.add_column(sa.Column("link_username", sa.String(), nullable=True))
        batch.create_foreign_key(
            "fk_oauth_login_states_link_username", "users", ["link_username"], ["username"], ondelete="CASCADE"
        )
        batch.create_index("ix_oauth_login_states_link_username", ["link_username"])


def downgrade():
    with op.batch_alter_table("oauth_login_states") as batch:
        batch.drop_index("ix_oauth_login_states_link_username")
        batch.drop_constraint("fk_oauth_login_states_link_username", type_="foreignkey")
        batch.drop_column("link_username")
