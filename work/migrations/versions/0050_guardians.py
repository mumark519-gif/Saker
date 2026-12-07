"""Guardians: several per project, real checks of what they look after, and measured results of applied ideas."""
import sqlalchemy as sa
from alembic import op

revision = "0050_guardians"
down_revision = "0049_saker_care"
branch_labels = None
depends_on = None


def _columns(inspector, table):
    return {c["name"] for c in inspector.get_columns(table)}


def upgrade():
    inspector = sa.inspect(op.get_bind())
    plans = _columns(inspector, "care_plans")
    unique_project = [i for i in inspector.get_indexes("care_plans") if i["column_names"] == ["project_id"] and i.get("unique")]
    with op.batch_alter_table("care_plans") as batch:
        for index in unique_project:
            batch.drop_index(index["name"])
        if unique_project:
            batch.create_index("ix_care_plans_project_id", ["project_id"], unique=False)
        for constraint in inspector.get_unique_constraints("care_plans"):
            if constraint["column_names"] == ["project_id"]:
                batch.drop_constraint(constraint["name"], type_="unique")
        if "name" not in plans:
            batch.add_column(sa.Column("name", sa.String(120), nullable=False, server_default="Saker Care"))
        if "kind" not in plans:
            batch.add_column(sa.Column("kind", sa.String(32), nullable=False, server_default="general"))
        if "assets_json" not in plans:
            batch.add_column(sa.Column("assets_json", sa.JSON(), nullable=True))
        if "checks_json" not in plans:
            batch.add_column(sa.Column("checks_json", sa.JSON(), nullable=True))
        if "last_check_at" not in plans:
            batch.add_column(sa.Column("last_check_at", sa.DateTime(timezone=True), nullable=True))
            batch.create_index("ix_care_plans_last_check_at", ["last_check_at"])
    ideas = _columns(inspector, "care_ideas")
    with op.batch_alter_table("care_ideas") as batch:
        if "baseline_json" not in ideas:
            batch.add_column(sa.Column("baseline_json", sa.JSON(), nullable=True))
        if "result_json" not in ideas:
            batch.add_column(sa.Column("result_json", sa.JSON(), nullable=True))
        if "measured_at" not in ideas:
            batch.add_column(sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    with op.batch_alter_table("care_ideas") as batch:
        for name in ("measured_at", "result_json", "baseline_json"):
            batch.drop_column(name)
    with op.batch_alter_table("care_plans") as batch:
        batch.drop_index("ix_care_plans_last_check_at")
        for name in ("last_check_at", "checks_json", "assets_json", "kind", "name"):
            batch.drop_column(name)
