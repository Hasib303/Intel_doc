"""Dependency-injection wiring. Handlers depend on services; services on repositories."""
from typing import Iterator

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.llm_models.gemini import GeminiClient
from app.repositories.document_repository import DocumentRepository
from app.services.comparison_service import ComparisonService
from app.services.document_service import DocumentService
from app.services.extraction_service import ExtractionService
from app.services.ingestion_service import IngestionService
from app.services.processing_service import ProcessingService
from app.services.validation_service import ValidationService


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


def get_document_service(db: Session = Depends(get_db)) -> DocumentService:
    return DocumentService(DocumentRepository(db), ValidationService())


def get_gemini_client() -> GeminiClient:
    return GeminiClient(settings.gemini_api_key, settings.gemini_model)


def get_extraction_service() -> ExtractionService:
    return ExtractionService(get_gemini_client())


def get_comparison_service(
    db: Session = Depends(get_db),
    gemini: GeminiClient = Depends(get_gemini_client),
) -> ComparisonService:
    return ComparisonService(DocumentRepository(db), gemini)


def run_processing_job(document_id: str) -> None:
    """Background job entrypoint: owns its own DB session (not tied to the request)."""
    with SessionLocal() as db:
        repo = DocumentRepository(db)
        ProcessingService(
            repo, IngestionService(), get_extraction_service(), ValidationService()
        ).process(document_id)
