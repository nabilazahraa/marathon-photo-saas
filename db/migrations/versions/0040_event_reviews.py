"""P6-067: platform approval of first events, banners and logos, and hiding one event."""

from pathlib import Path

from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade():
    statement = (Path(__file__).resolve().parents[1] / "0040_event_reviews.sql").read_text(
        encoding="utf-8"
    )
    op.get_bind().exec_driver_sql(statement, execution_options={"no_parameters": True})


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
