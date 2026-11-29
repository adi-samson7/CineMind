"""TMDB artwork

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "title_artwork",
        sa.Column(
            "title_id", sa.Integer(), sa.ForeignKey("titles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("poster_url", sa.String(600)),
        sa.Column("backdrop_url", sa.String(600)),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_title_artwork_checked_at", "title_artwork", ["checked_at"])


def downgrade() -> None:
    op.drop_table("title_artwork")
