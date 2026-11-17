"""Registration status on roster import rows (P2-010, SRS 6.2); review pending."""

from pathlib import Path

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    sql = (Path(__file__).resolve().parents[1] / "0006_import_row_status.sql").read_text()
    op.get_bind().exec_driver_sql(sql)


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
