"""P4-004 part 3: the record of staff clearing an enrolled face."""

from pathlib import Path

from alembic import op

revision = "0028"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade():
    statement = (
        Path(__file__).resolve().parents[1] / "0028_face_enrollment_clearances.sql"
    ).read_text(encoding="utf-8")
    op.get_bind().exec_driver_sql(statement, execution_options={"no_parameters": True})


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
