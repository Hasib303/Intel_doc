import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func, literal_column
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(10))
    file_path: Mapped[str] = mapped_column(String(500))
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|processing|completed|needs_review|failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    result: Mapped["ExtractedResult | None"] = relationship(back_populates="document", uselist=False, cascade="all, delete-orphan", lazy="selectin")
    issues: Mapped[list["ValidationIssue"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    events: Mapped[list["ProcessingEvent"]] = relationship(cascade="all, delete-orphan", lazy="selectin", order_by="ProcessingEvent.created_at")


class KnowledgeIndex(Base):
    __tablename__ = "knowledge_index"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[str | None] = mapped_column(String(36))
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExtractedResult(Base):
    __tablename__ = "extracted_results"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    invoice_number: Mapped[str | None] = mapped_column(String(100), index=True, nullable=True)
    invoice_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    supplier_name: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    customer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subtotal: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    tax: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    total: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    line_items: Mapped[list] = mapped_column(JSON, default=list)
    uncertain_fields: Mapped[list] = mapped_column(JSON, default=list)
    manually_corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    document: Mapped[Document] = relationship(back_populates="result")


class ValidationIssue(Base):
    __tablename__ = "validation_issues"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(50))
    field: Mapped[str | None] = mapped_column(String(50), nullable=True)
    severity: Mapped[str] = mapped_column(String(10), default="error")
    message: Mapped[str] = mapped_column(Text)


class ProcessingEvent(Base):
    __tablename__ = "processing_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(30))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


document_search_vector = func.to_tsvector(literal_column("'english'::regconfig"), Document.extracted_text)
document_search_index = Index("ix_documents_text_fts", document_search_vector, postgresql_using="gin")
Document.__table__.append_constraint(document_search_index)
