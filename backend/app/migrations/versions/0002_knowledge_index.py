"""Bring the knowledge index table under Alembic management."""

from alembic import op
import sqlalchemy as sa


revision = "0002_knowledge_index"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_index",
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.String(36)),
        sa.Column("retry_at", sa.DateTime(timezone=True)),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("knowledge_index")
