import hashlib
import os
import re
import uuid

from app.core.config import settings
from app.repositories.document_repository import DocumentRepository
from app.services.embedding_service import EmbeddingService
from app.services.validation_service import ValidationService

RESULT_KEYS = ("invoice_number", "invoice_date", "supplier_name", "customer_name",
               "subtotal", "tax", "total", "currency", "line_items", "uncertain_fields")


class DocumentError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class DocumentService:
    def __init__(self, repo: DocumentRepository, embedder: EmbeddingService, validator: ValidationService):
        self.repo, self.embedder, self.validator = repo, embedder, validator

    def register_upload(self, filename: str, content: bytes):
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in settings.allowed_extensions:
            raise DocumentError(f"Unsupported file type '.{ext}'", 415)
        if len(content) > settings.max_upload_mb * 1024 * 1024:
            raise DocumentError("File too large", 413)
        if not content:
            raise DocumentError("Empty file")
        os.makedirs(settings.upload_dir, exist_ok=True)
        path = os.path.join(settings.upload_dir, f"{uuid.uuid4().hex}.{ext}")  # never trust client filename for paths
        with open(path, "wb") as f:
            f.write(content)
        safe_name = re.sub(r"[^\w.\- ]", "_", os.path.basename(filename))[:255]
        return self.repo.create(filename=safe_name, file_type=ext, file_path=path,
                                content_hash=hashlib.sha256(content).hexdigest(), status="queued")

    def get(self, doc_id: str):
        doc = self.repo.get(doc_id)
        if not doc:
            raise DocumentError("Document not found", 404)
        return doc

    def list(self, status, limit, offset):
        return self.repo.list(status, limit, offset)

    def correct(self, doc_id: str, changes: dict):
        doc = self.get(doc_id)
        merged = {**self._current(doc), **changes, "uncertain_fields": []}
        res = self.repo.upsert_result(doc_id, merged, corrected=True)
        data = self._current(doc, res)
        issues = self.validator.validate(data, self.repo.find_duplicate_ids(res.invoice_number, res.supplier_name, doc_id))
        self.repo.replace_issues(doc_id, issues)
        self.repo.update(doc, status="needs_review" if issues else "completed")
        self.repo.add_event(doc_id, "correction", f"Manual correction of: {', '.join(changes)}")
        return doc

    def prepare_reprocess(self, doc_id: str):
        doc = self.get(doc_id)
        if doc.status in ("processing", "queued"):
            raise DocumentError("Document is already being processed", 409)
        self.repo.update(doc, status="queued", error=None)
        self.repo.add_event(doc_id, "reprocess", "Reprocessing requested")
        return doc

    def search(self, q: str, mode: str, limit: int):
        if mode == "semantic":
            return self.repo.semantic_search(self.embedder.embed_query(q), limit)
        return self.repo.keyword_search(q, limit)

    @staticmethod
    def _current(doc, res=None) -> dict:
        r = res or doc.result
        return {k: getattr(r, k) for k in RESULT_KEYS} if r else {}
