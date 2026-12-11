"""Dependency-injection wiring. Handlers depend on services; services on repositories."""
from typing import Iterator

import httpx
from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.repositories.document_repository import DocumentRepository
from app.repositories.knowledge_repository import KnowledgeRepository
from app.repositories.vector_repository import VectorRepository
from app.services.document_service import DocumentService
from app.services.embedding_service import DIMENSIONS, EmbeddingService
from app.services.knowledge_service import KnowledgeService
from app.services.extraction_service import ExtractionService
from app.services.ingestion_service import IngestionService
from app.services.processing_service import ProcessingService
from app.services.validation_service import ValidationService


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


def get_search_service(db: Session = Depends(get_db)) -> Iterator[DocumentService]:
    repo = DocumentRepository(db)
    if not settings.knowledge_enabled:
        yield DocumentService(repo, ValidationService())
        return
    with httpx.Client(timeout=5) as client:
        yield DocumentService(repo, ValidationService(), build_knowledge_service(db, client))


def run_processing_job(document_id: str) -> None:
    """Background job entrypoint: owns its own DB session (not tied to the request)."""
    with SessionLocal() as db:
        repo = DocumentRepository(db)
        ProcessingService(
            repo, IngestionService(), ExtractionService(), ValidationService()
        ).process(document_id)
