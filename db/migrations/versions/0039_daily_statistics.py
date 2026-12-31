"""P6-065: daily totals for the platform admin Statistics page."""

from pathlib import Path

from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade():
    statement = (Path(__file__).resolve().parents[1] / "0039_daily_statistics.sql").read_text(
        encoding="utf-8"
    )
    op.get_bind().exec_driver_sql(statement, execution_options={"no_parameters": True})


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
