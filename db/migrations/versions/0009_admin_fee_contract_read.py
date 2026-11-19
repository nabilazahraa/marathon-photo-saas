"""Scoped platform-admin contract read; independent review pending."""

from pathlib import Path

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    sql = (Path(__file__).resolve().parents[1] / "0009_admin_fee_contract_read.sql").read_text()
    op.get_bind().exec_driver_sql(sql)


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
