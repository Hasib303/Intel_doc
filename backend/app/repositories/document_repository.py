from __future__ import annotations
"""Data-access layer: every SQL query lives here."""
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, defer, lazyload

from app.models.entities import Document, ExtractedResult, ProcessingEvent, ValidationIssue, document_search_vector

RESULT_FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency", "line_items", "uncertain_fields"]
DOCUMENT_SUMMARIES = (
    select(Document)
    .options(defer(Document.extracted_text), lazyload(Document.issues), lazyload(Document.events))
    .order_by(Document.created_at.desc(), Document.id.desc())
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

    def get(self, doc_id: str) -> Document | None:
        return self.db.get(Document, doc_id)

    def list(self, status: str | None, limit: int, offset: int) -> list[Document]:
        stmt = DOCUMENT_SUMMARIES.limit(limit).offset(offset)
        if status:
            stmt = stmt.where(Document.status == status)
        return list(self.db.scalars(stmt))

    def update(self, doc: Document, **kw) -> Document:
        for k, v in kw.items():
            setattr(doc, k, v)
        self.db.commit()
        return doc

    def upsert_result(self, doc_id: str, data: dict, corrected: bool = False) -> ExtractedResult:
        res = self.db.get(ExtractedResult, doc_id) or ExtractedResult(document_id=doc_id)
        for f in RESULT_FIELDS:
            if f in data:
                setattr(res, f, data[f])
        if corrected:
            res.manually_corrected = True
        self.db.add(res)
        self.db.commit()
        return res

    def replace_issues(self, doc_id: str, issues: list[dict]) -> None:
        self.db.query(ValidationIssue).filter_by(document_id=doc_id).delete()
        self.db.add_all(ValidationIssue(document_id=doc_id, **i) for i in issues)
        self.db.commit()
        self.db.expire_all()

    def add_event(self, doc_id: str, stage: str, message: str) -> None:
        self.db.add(ProcessingEvent(document_id=doc_id, stage=stage, message=message))
        self.db.commit()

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
        stmt = (
            DOCUMENT_SUMMARIES.outerjoin(ExtractedResult)
            .where(or_(
                ts,
                Document.filename.icontains(q, autoescape=True),
                ExtractedResult.invoice_number.icontains(q, autoescape=True),
                ExtractedResult.supplier_name.icontains(q, autoescape=True),
                ExtractedResult.customer_name.icontains(q, autoescape=True),
            ))
            .limit(limit)
        )
        return list(self.db.scalars(stmt))
