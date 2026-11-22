"""P3-010 durable scoped upload cleanup and batch reconciliation."""

from pathlib import Path

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    sql = (Path(__file__).resolve().parents[1] / "0013_upload_cleanup.sql").read_text(
        encoding="utf-8-sig"
    )
    op.get_bind().exec_driver_sql(sql, execution_options={"no_parameters": True})


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
