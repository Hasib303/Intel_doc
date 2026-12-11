from __future__ import annotations
"""Data-access layer: every SQL query lives here."""
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, defer, lazyload

from app.models.entities import Document, ExtractedResult, ProcessingEvent, ValidationIssue, document_search_vector

RESULT_FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency", "line_items", "uncertain_fields"]
NEWEST_FIRST = (Document.created_at.desc(), Document.id.desc())
DOCUMENT_SUMMARIES = (
    select(Document)
    .options(defer(Document.extracted_text), lazyload(Document.issues), lazyload(Document.events))
    .order_by(*NEWEST_FIRST)
)


class DocumentRepository:
    def __init__(self, db: Session):
        self.db = db

    def transaction(self):
        return self.db.begin()

    def create_many(self, uploads: list[dict]) -> list[Document]:
        docs = [Document(**upload) for upload in uploads]
        with self.transaction():
            self.db.add_all(docs)
        return docs

    def get(self, doc_id: str, *, for_update: bool = False) -> Document | None:
        return self.db.get(Document, doc_id, with_for_update=for_update or None)

    def list(self, status: str | None, limit: int, offset: int) -> list[Document]:
        stmt = DOCUMENT_SUMMARIES.limit(limit).offset(offset)
        if status:
            stmt = stmt.where(Document.status == status)
        return list(self.db.scalars(stmt))

    def upsert_result(self, doc: Document, data: dict, corrected: bool = False) -> None:
        if doc.result is None:
            doc.result = ExtractedResult()
        for f in RESULT_FIELDS:
            if f in data:
                setattr(doc.result, f, data[f])
        if corrected:
            doc.result.manually_corrected = True

    def replace_issues(self, doc: Document, issues: list[dict]) -> None:
        doc.issues = [ValidationIssue(**issue) for issue in issues]

    def add_event(self, doc: Document, stage: str, message: str) -> None:
        doc.events.append(ProcessingEvent(stage=stage, message=message))

    def find_duplicate_ids(self, invoice_number: str | None, supplier: str | None, exclude_id: str) -> list[str]:
        if not invoice_number:
            return []
        stmt = select(ExtractedResult.document_id).where(
            ExtractedResult.invoice_number == invoice_number,
            func.lower(func.coalesce(ExtractedResult.supplier_name, "")) == (supplier or "").lower(),
            ExtractedResult.document_id != exclude_id,
        )
        return list(self.db.scalars(stmt))

    def keyword_search(self, q: str, limit: int) -> list[Document]:
        ts = document_search_vector.op("@@")(func.plainto_tsquery("english", q))
        exact_match = or_(
            func.lower(Document.filename) == func.lower(q),
            func.lower(ExtractedResult.invoice_number) == func.lower(q),
        )
        stmt = (
            DOCUMENT_SUMMARIES.outerjoin(ExtractedResult)
            .where(or_(
                ts,
                Document.filename.icontains(q, autoescape=True),
                ExtractedResult.invoice_number.icontains(q, autoescape=True),
                ExtractedResult.supplier_name.icontains(q, autoescape=True),
                ExtractedResult.customer_name.icontains(q, autoescape=True),
            ))
            .order_by(None)
            .order_by(case((exact_match, 0), else_=1), *NEWEST_FIRST)
            .limit(limit)
        )
        return list(self.db.scalars(stmt))
