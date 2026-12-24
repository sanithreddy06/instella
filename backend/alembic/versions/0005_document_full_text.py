"""Add PostgreSQL GIN indexing for authorized document keyword search."""
from alembic import op

revision = "0005_document_full_text"
down_revision = "0004_document_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX ix_document_chunks_full_text ON document_chunks USING gin "
            "(to_tsvector('simple'::regconfig, coalesce(section_heading, '') || ' ' || content))"
        )


def downgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        op.drop_index("ix_document_chunks_full_text", table_name="document_chunks")
