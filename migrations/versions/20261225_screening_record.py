"""Secret screening record of a generation (#548, spec 026 FR-014)."""

from alembic import op

revision = "20261225_screening_record"
down_revision = "20261202_occurrence_blocks"
branch_labels = None
depends_on = None


def upgrade():
    # Null means not screened, which is every row that predates this column.
    op.execute(
        "ALTER TABLE ingestion_service.ingestion_requests "
        "ADD COLUMN screening_record json"
    )


def downgrade():
    op.execute(
        "ALTER TABLE ingestion_service.ingestion_requests DROP COLUMN screening_record"
    )
