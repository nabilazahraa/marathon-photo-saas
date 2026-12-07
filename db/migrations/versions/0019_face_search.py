"""P4-003 selfie face search: organizer attestation, event face indexing and retention."""

from pathlib import Path

from alembic import op

revision = "0019"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade():
    statement = (Path(__file__).resolve().parents[1] / "0019_face_search.sql").read_text(
        encoding="utf-8"
    )
    op.get_bind().exec_driver_sql(statement, execution_options={"no_parameters": True})


def downgrade():
    raise RuntimeError("Forward-only migrations: submit a reviewed corrective SQL migration")
