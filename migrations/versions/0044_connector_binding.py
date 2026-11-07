"""Bind connector approvals to the admitted connection snapshot."""

import sqlalchemy as sa
from alembic import op

revision = "0044_connector_binding"
down_revision = "0043_schema_contract"
branch_labels = None
depends_on = None


def upgrade():
    # Historical actions remain unbound: new code fails them closed instead of
    # retroactively approving credentials the user never reviewed for that action.
    op.add_column("connector_actions", sa.Column("connection_binding", sa.String(64), nullable=True))


def downgrade():
    # An older executor ignores this security boundary. Do not make outstanding
    # requests executable by silently dropping their admission evidence.
    pending = op.get_bind().execute(sa.text(
        "SELECT COUNT(*) FROM connector_actions WHERE status IN ('pending_approval', 'running')"
    )).scalar()
    if pending:
        raise RuntimeError("Unfinished connector actions must be resolved before downgrading.")
    op.drop_column("connector_actions", "connection_binding")
