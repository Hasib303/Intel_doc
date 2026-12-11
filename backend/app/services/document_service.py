import hashlib
import re
import uuid
from pathlib import Path
from typing import BinaryIO

from app.core.config import settings
from app.models.entities import Document
from app.repositories.document_repository import DocumentRepository
from app.services.knowledge_service import KnowledgeService
from app.services.validation_service import ValidationService

RESULT_KEYS = ("invoice_number", "invoice_date", "supplier_name", "customer_name",
               "subtotal", "tax", "total", "currency", "line_items", "uncertain_fields")


class DocumentError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class DocumentService:
    def __init__(self, repo: DocumentRepository, validator: ValidationService, knowledge: KnowledgeService | None = None):
        self.repo, self.validator = repo, validator
        self.knowledge = knowledge

    def register_uploads(self, files: list[tuple[str, BinaryIO]]) -> list[Document]:
        validated = []
        for filename, content in files:
            ext = Path(filename).suffix.removeprefix(".").lower()
            if ext not in settings.allowed_extensions:
                raise DocumentError(f"Unsupported file type '.{ext}'", 415)
            size = content.seek(0, 2)
            content.seek(0)
            if size > settings.max_upload_mb * 1024 * 1024:
                raise DocumentError("File too large", 413)
            if size == 0:
                raise DocumentError("Empty file")
            safe_name = re.sub(r"[^\w.\- ]", "_", Path(filename).name)[:255]
            validated.append((safe_name, ext, content))

        upload_dir = Path(settings.upload_dir)
        upload_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        uploads = []
        try:
            for filename, ext, content in validated:
                path = upload_dir / f"{uuid.uuid4().hex}.{ext}"
                digest = hashlib.sha256()
                with path.open("xb") as destination:
                    paths.append(path)
                    while chunk := content.read(1024 * 1024):
                        digest.update(chunk)
                        destination.write(chunk)
                uploads.append(dict(filename=filename, file_type=ext, file_path=str(path),
                                    content_hash=digest.hexdigest(), status="queued"))
            return self.repo.create_many(uploads)
        except Exception:
            for path in paths:
                path.unlink(missing_ok=True)
            raise

    def get(self, doc_id: str, *, for_update: bool = False) -> Document:
        doc = self.repo.get(doc_id, for_update=for_update)
        if not doc:
            raise DocumentError("Document not found", 404)
        return doc

    def list(self, status, limit, offset):
        return self.repo.list(status, limit, offset)

    def correct(self, doc_id: str, changes: dict):
        if not changes:
            raise DocumentError("Provide at least one field to correct", 422)
        with self.repo.transaction():
            doc = self.get(doc_id, for_update=True)
            if doc.status in ("processing", "queued"):
                raise DocumentError("Document is still being processed", 409)
            current = self._current(doc)
            merged = {**current, **changes}
            merged["line_items"] = merged.get("line_items") or []
            merged["uncertain_fields"] = [
                field for field in current.get("uncertain_fields") or [] if field not in changes
            ]
            duplicates = self.repo.find_duplicate_ids(merged.get("invoice_number"), merged.get("supplier_name"), doc.id)
            issues = self.validator.validate(merged, duplicates)
            self.repo.upsert_result(doc, merged, corrected=True)
            self.repo.replace_issues(doc, issues)
            doc.status = "needs_review" if self.validator.needs_review(issues) else "completed"
            doc.error = None
            self.repo.invalidate_knowledge(doc.id)
            self.repo.add_event(doc, "correction", f"Manual correction of: {', '.join(changes)}")
        return doc

    def prepare_reprocess(self, doc_id: str):
        with self.repo.transaction():
            doc = self.get(doc_id, for_update=True)
            if doc.status in ("processing", "queued"):
                raise DocumentError("Document is already being processed", 409)
            doc.status = "queued"
            doc.error = None
            self.repo.invalidate_knowledge(doc.id)
            self.repo.add_event(doc, "reprocess", "Reprocessing requested")
        return doc

    def search(self, q: str, limit: int):
        keyword = self.repo.keyword_search(q, limit)
        if self.knowledge is None or len(keyword) == limit:
            return keyword
        seen = {doc.id for doc in keyword}
        semantic = self.knowledge.search(q, limit * 2)
        return (keyword + [doc for doc in semantic if doc.id not in seen])[:limit]

    @staticmethod
    def _current(doc: Document) -> dict:
        r = doc.result
        return {k: getattr(r, k) for k in RESULT_KEYS} if r else {}
