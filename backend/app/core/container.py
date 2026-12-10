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
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_repository(db: Session = Depends(get_db)) -> DocumentRepository:
    return DocumentRepository(db)


def get_embedding_service() -> EmbeddingService:
    return EmbeddingService()


def get_validation_service() -> ValidationService:
    return ValidationService()


def get_document_service(
    repo: DocumentRepository = Depends(get_repository),
    embedder: EmbeddingService = Depends(get_embedding_service),
    validator: ValidationService = Depends(get_validation_service),
) -> DocumentService:
    return DocumentService(repo, embedder, validator)


def run_processing_job(document_id: str) -> None:
    """Background job entrypoint: owns its own DB session (not tied to the request)."""
    with SessionLocal() as db:
        repo = DocumentRepository(db)
        ProcessingService(
            repo, IngestionService(), ExtractionService(), ValidationService(), EmbeddingService()
        ).process(document_id)
