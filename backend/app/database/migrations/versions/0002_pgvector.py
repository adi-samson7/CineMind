"""pgvector column and index for semantic neighbours (PostgreSQL only)

Skipped on SQLite and on PostgreSQL servers without the extension; the
application then computes similarity in memory.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    available = bind.execute(
        sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
    ).scalar()
    if not available:
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # Untyped so different embedding models can coexist; the index covers the default size.
    op.execute("ALTER TABLE title_embeddings ADD COLUMN IF NOT EXISTS embedding_vec vector")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_title_embeddings_vec ON title_embeddings "
        "USING hnsw ((embedding_vec::vector(384)) vector_cosine_ops) WHERE dim = 384"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP INDEX IF EXISTS ix_title_embeddings_vec")
    op.execute("ALTER TABLE title_embeddings DROP COLUMN IF EXISTS embedding_vec")
