from datetime import datetime

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, lazyload

from app.models.entities import Document, KnowledgeIndex
from app.repositories.document_repository import DOCUMENT_SUMMARIES

SEARCHABLE = ("completed", "needs_review")


class KnowledgeRepository:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _pending(statement):
        return statement.outerjoin(KnowledgeIndex, KnowledgeIndex.document_id == Document.id).where(
            Document.status.in_((*SEARCHABLE, "failed")),
            KnowledgeIndex.revision.is_(None),
            or_(KnowledgeIndex.retry_at.is_(None), KnowledgeIndex.retry_at <= func.now()),
        )

    def pending_document_ids(self, limit: int) -> list[str]:
        stmt = self._pending(select(Document.id)).order_by(Document.created_at, Document.id).limit(limit)
        return list(self.db.scalars(stmt))

    def pending_document(self, doc_id: str) -> Document | None:
        stmt = (
            self._pending(select(Document))
            .where(Document.id == doc_id)
            .options(lazyload(Document.issues), lazyload(Document.events))
            .with_for_update(of=Document, skip_locked=True)
        )
        return self.db.scalar(stmt)

    def set_state(self, doc_id: str, *, revision: str | None = None, retry_at: datetime | None = None) -> None:
        state = self.db.get(KnowledgeIndex, doc_id)
        if state is None:
            state = KnowledgeIndex(document_id=doc_id)
            self.db.add(state)
        state.revision = revision
        state.retry_at = retry_at

    def reset(self) -> None:
        self.db.execute(delete(KnowledgeIndex))

    def current_matches(self, hits: dict[str, str]) -> list[Document]:
        if not hits:
            return []
        stmt = (
            DOCUMENT_SUMMARIES.add_columns(KnowledgeIndex.revision)
            .join(KnowledgeIndex)
            .where(Document.id.in_(hits), Document.status.in_(SEARCHABLE))
        )
        matches = {doc.id: doc for doc, revision in self.db.execute(stmt) if hits[doc.id] == revision}
        return [matches[doc_id] for doc_id in hits if doc_id in matches]
