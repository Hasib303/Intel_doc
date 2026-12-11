"""Dependency-injection wiring. Handlers depend on services; services on repositories."""
from typing import Iterator

import httpx
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.llm_models.gemini import GeminiClient
from app.repositories.document_repository import DocumentRepository
from app.repositories.knowledge_repository import KnowledgeRepository
from app.repositories.vector_repository import VectorRepository
from app.services.comparison_service import ComparisonService
from app.services.document_service import DocumentService
from app.services.embedding_service import DIMENSIONS, EmbeddingService
from app.services.knowledge_service import KnowledgeService
from app.services.extraction_service import ExtractionService
from app.services.ingestion_service import IngestionService
from app.services.processing_service import ProcessingService
from app.services.validation_service import ValidationService
from app.workers.queue.queue import JobQueue


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


def build_knowledge_service(db: Session, client: httpx.Client) -> KnowledgeService:
    return KnowledgeService(
        KnowledgeRepository(db),
        VectorRepository(client, settings.qdrant_url, settings.qdrant_collection, DIMENSIONS),
        EmbeddingService(client, settings.llama_server_url),
        settings.semantic_score_threshold,
    )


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


def get_search_service(db: Session = Depends(get_db)) -> Iterator[DocumentService]:
    repo = DocumentRepository(db)
    if not settings.knowledge_enabled:
        yield DocumentService(repo, ValidationService())
        return
    with httpx.Client(timeout=5) as client:
        yield DocumentService(repo, ValidationService(), build_knowledge_service(db, client))


def get_job_queue(request: Request) -> JobQueue:
    return request.app.state.job_queue


def build_processing_service(db: Session) -> ProcessingService:
    return ProcessingService(
        DocumentRepository(db), IngestionService(), get_extraction_service(), ValidationService()
    )
