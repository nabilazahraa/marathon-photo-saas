"""P3-007 durable validation and publication; independent review pending."""

from pathlib import Path

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    sql = (Path(__file__).resolve().parents[1] / "0011_photo_validation.sql").read_text(
        encoding="utf-8-sig"
    )
    op.get_bind().exec_driver_sql(sql)


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
