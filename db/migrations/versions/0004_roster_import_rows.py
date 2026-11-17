"""S7 roster import staging rows and error report (P2-004); review pending."""

from pathlib import Path

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    sql = (Path(__file__).resolve().parents[1] / "0004_roster_import_rows.sql").read_text()
    op.get_bind().exec_driver_sql(sql)


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
