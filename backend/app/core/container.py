"""Dependency-injection wiring. Handlers depend on services; services on repositories."""
from typing import Iterator

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.repositories.document_repository import DocumentRepository
from app.services.document_service import DocumentService
from app.services.embedding_service import EmbeddingService
from app.services.extraction_service import ExtractionService
from app.services.ingestion_service import IngestionService
from app.services.processing_service import ProcessingService
from app.services.validation_service import ValidationService


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


def get_document_service(db: Session = Depends(get_db)) -> DocumentService:
    return DocumentService(DocumentRepository(db), EmbeddingService(), ValidationService())


def backfill_document_embeddings() -> None:
    embedder = EmbeddingService()
    with SessionLocal() as db:
        repo = DocumentRepository(db)
        while documents := repo.missing_embeddings(limit=32):
            for document_id, text in documents:
                repo.backfill_embedding(document_id, text, embedder.embed_document(text))
            db.commit()


def run_processing_job(document_id: str) -> None:
    """Background job entrypoint: owns its own DB session (not tied to the request)."""
    with SessionLocal() as db:
        repo = DocumentRepository(db)
        ProcessingService(
            repo, IngestionService(), ExtractionService(), ValidationService(), EmbeddingService()
        ).process(document_id)
