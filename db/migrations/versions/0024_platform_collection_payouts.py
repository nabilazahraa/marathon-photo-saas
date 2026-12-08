"""P5-005 platform collection and organizer payouts."""

from pathlib import Path

from alembic import op

revision = "0024"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade():
    statement = (
        Path(__file__).resolve().parents[1] / "0024_platform_collection_payouts.sql"
    ).read_text(encoding="utf-8")
    op.get_bind().exec_driver_sql(statement, execution_options={"no_parameters": True})


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
