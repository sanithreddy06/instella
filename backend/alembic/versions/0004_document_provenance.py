"""Store source sections and the published document index generation."""

import sqlalchemy as sa
from alembic import op

revision = "0004_document_provenance"
down_revision = "0003_lockout_email_queue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("source_sections", sa.JSON(), nullable=True))
    op.add_column("documents", sa.Column("index_version", sa.String(32), nullable=True))
    op.add_column("document_chunks", sa.Column("index_version", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("document_chunks", "index_version")
    op.drop_column("documents", "index_version")
    op.drop_column("documents", "source_sections")
