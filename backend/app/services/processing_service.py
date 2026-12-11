import logging

from sqlalchemy.exc import SQLAlchemyError

from app.processors.errors import ProcessingError
from app.repositories.document_repository import ACTIVE_STATUSES, DocumentRepository
from app.services.extraction_service import ExtractionService
from app.services.ingestion_service import IngestionService
from app.services.validation_service import ValidationService

log = logging.getLogger(__name__)


class ProcessingService:
    """Orchestrates the pipeline: ingest -> extract -> validate."""

    def __init__(self, repo: DocumentRepository, ingestion: IngestionService, extractor: ExtractionService,
                 validator: ValidationService):
        self.repo, self.ingestion, self.extractor, self.validator = repo, ingestion, extractor, validator

    def process(self, doc_id: str) -> None:
        with self.repo.transaction():
            doc = self.repo.get(doc_id, for_update=True)
            if doc is None or doc.status not in ACTIVE_STATUSES:
                return
            if doc.status == "queued":
                self.repo.add_event(doc, "ingest", "Extracting text")
            else:
                self.repo.add_event(doc, "resume", "Resuming interrupted processing")
            doc.status = "processing"
            doc.error = None

        try:
            text, pages = self.ingestion.extract(doc.file_path, doc.file_type)
            with self.repo.transaction():
                doc.extracted_text = text
                doc.page_count = pages
                self.repo.add_event(doc, "extract", f"AI extraction ({pages} page/sheet units)")

            data = self.extractor.extract(text)
            with self.repo.transaction():
                duplicates = self.repo.find_duplicate_ids(data.get("invoice_number"), data.get("supplier_name"), doc_id)
                issues = self.validator.validate(data, duplicates)
                self.repo.upsert_result(doc, data)
                self.repo.replace_issues(doc, issues)
                doc.status = "needs_review" if self.validator.needs_review(issues) else "completed"
                self.repo.add_event(doc, "done", f"Finished: {doc.status} ({len(issues)} issues)")
        except SQLAlchemyError:
            raise
        except Exception as exc:
            if isinstance(exc, ProcessingError):
                message = str(exc)
            else:
                log.exception("Processing failed for document %s", doc_id)
                message = "Unexpected error while processing the document"
            with self.repo.transaction():
                doc.status = "failed"
                doc.error = message
                self.repo.add_event(doc, "failed", message)
