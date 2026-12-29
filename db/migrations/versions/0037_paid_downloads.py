"""P6-054: a paid photo stays downloadable until the gallery closes."""

from pathlib import Path

from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade():
    statement = (Path(__file__).resolve().parents[1] / "0037_paid_downloads.sql").read_text(
        encoding="utf-8"
    )
    op.get_bind().exec_driver_sql(statement, execution_options={"no_parameters": True})


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
