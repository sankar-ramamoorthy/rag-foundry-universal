"""Supplemental file declaration occurrence blocks (#468)."""

from alembic import op

revision = "20261202_occurrence_blocks"
down_revision = "20261121_node_source_span"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE ingestion_service.document_nodes
        ADD COLUMN occurrence_count integer CHECK (occurrence_count >= 0),
        ADD COLUMN occurrence_coverage json
    """)
    op.execute("""
        CREATE TABLE ingestion_service.declaration_blocks (
            document_id uuid NOT NULL REFERENCES
                ingestion_service.document_nodes(document_id) ON DELETE CASCADE,
            block_no integer NOT NULL CHECK (block_no >= 0),
            entries jsonb NOT NULL CHECK (
                jsonb_typeof(entries) = 'array' AND
                jsonb_array_length(entries) BETWEEN 1 AND 64
            ),
            payload_bytes integer NOT NULL CHECK (payload_bytes > 0),
            PRIMARY KEY (document_id, block_no)
        )
    """)


def downgrade():
    op.execute("DROP TABLE ingestion_service.declaration_blocks")
    op.execute(
        "ALTER TABLE ingestion_service.document_nodes DROP COLUMN occurrence_count,"
        " DROP COLUMN occurrence_coverage"
    )
