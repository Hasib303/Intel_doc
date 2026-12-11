import logging

from app.processors.errors import ProcessingError
from app.repositories.document_repository import DocumentRepository
from app.services.embedding_service import EmbeddingService
from app.services.extraction_service import ExtractionService
from app.services.ingestion_service import IngestionService
from app.services.validation_service import ValidationService

log = logging.getLogger(__name__)


class ProcessingService:
    """Orchestrates the pipeline: ingest -> embed -> extract -> validate."""

    def __init__(self, repo: DocumentRepository, ingestion: IngestionService, extractor: ExtractionService,
                 validator: ValidationService, embedder: EmbeddingService):
        self.repo, self.ingestion, self.extractor, self.validator, self.embedder = repo, ingestion, extractor, validator, embedder

    def process(self, doc_id: str) -> None:
        doc = self.repo.get(doc_id)
        if not doc:
            return
        self.repo.update(doc, status="processing", error=None)
        try:
            self.repo.add_event(doc_id, "ingest", "Extracting text")
            text, pages = self.ingestion.extract(doc.file_path, doc.file_type)
            self.repo.update(doc, extracted_text=text, page_count=pages, embedding=self.embedder.embed_document(text))
            self.repo.add_event(doc_id, "extract", f"AI extraction ({pages} page/sheet units)")
            data = self.extractor.extract(text)
            self.repo.upsert_result(doc_id, data)
            dups = self.repo.find_duplicate_ids(data.get("invoice_number"), data.get("supplier_name"), doc_id)
            issues = self.validator.validate(data, dups)
            self.repo.replace_issues(doc_id, issues)
            status = "needs_review" if self.validator.needs_review(issues) else "completed"
            self.repo.update(doc, status=status)
            self.repo.add_event(doc_id, "done", f"Finished: {status} ({len(issues)} issues)")
        except ProcessingError as e:
            self.repo.update(doc, status="failed", error=str(e))
            self.repo.add_event(doc_id, "failed", str(e))
        except Exception as e:  # unexpected
            log.exception("processing failed")
            self.repo.update(doc, status="failed", error=f"Unexpected error: {e}")
            self.repo.add_event(doc_id, "failed", str(e))
