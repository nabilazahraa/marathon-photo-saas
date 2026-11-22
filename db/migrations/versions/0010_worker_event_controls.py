"""P3-003 worker privacy and event controls; independent review pending."""

from pathlib import Path

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    sql = (Path(__file__).resolve().parents[1] / "0010_worker_event_controls.sql").read_text()
    op.get_bind().exec_driver_sql(sql)


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
