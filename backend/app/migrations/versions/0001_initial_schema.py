"""Create the PostgreSQL document schema."""

from alembic import op
import sqlalchemy as sa


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("file_type", sa.String(10), nullable=False),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("extracted_text", sa.Text()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_documents_content_hash", "documents", ["content_hash"])
    op.create_index("ix_documents_status", "documents", ["status"])
    op.create_index(
        "ix_documents_text_fts",
        "documents",
        [sa.text("to_tsvector('english'::regconfig, extracted_text)")],
        postgresql_using="gin",
    )

    op.create_table(
        "extracted_results",
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("invoice_number", sa.String(100)),
        sa.Column("invoice_date", sa.String(20)),
        sa.Column("supplier_name", sa.String(255)),
        sa.Column("customer_name", sa.String(255)),
        sa.Column("subtotal", sa.Numeric(14, 2)),
        sa.Column("tax", sa.Numeric(14, 2)),
        sa.Column("total", sa.Numeric(14, 2)),
        sa.Column("currency", sa.String(3)),
        sa.Column("line_items", sa.JSON(), nullable=False),
        sa.Column("uncertain_fields", sa.JSON(), nullable=False),
        sa.Column("manually_corrected", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_extracted_results_invoice_number", "extracted_results", ["invoice_number"])
    op.create_index("ix_extracted_results_supplier_name", "extracted_results", ["supplier_name"])

    op.create_table(
        "validation_issues",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("field", sa.String(50)),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
    )
    op.create_index("ix_validation_issues_document_id", "validation_issues", ["document_id"])

    op.create_table(
        "processing_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage", sa.String(30), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_processing_events_document_id", "processing_events", ["document_id"])


def downgrade() -> None:
    op.drop_table("processing_events")
    op.drop_table("validation_issues")
    op.drop_table("extracted_results")
    op.drop_table("documents")
