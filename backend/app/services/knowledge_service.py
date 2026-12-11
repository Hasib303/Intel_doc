import logging
from itertools import batched
from uuid import uuid4

import httpx

from app.models.entities import Document
from app.repositories.knowledge_repository import SEARCHABLE, KnowledgeRepository
from app.repositories.vector_repository import VectorRepository
from app.services.embedding_service import EmbeddingService

log = logging.getLogger(__name__)
BACKEND_ERRORS = (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError)

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150


def chunks(text: str):
    text = text.strip()
    while len(text) > CHUNK_SIZE:
        end = text.rfind(" ", CHUNK_SIZE // 2, CHUNK_SIZE)
        if end == -1:
            end = CHUNK_SIZE
        yield text[:end]
        text = text[end - CHUNK_OVERLAP:].lstrip()
    if text:
        yield text


class KnowledgeService:
    def __init__(
        self, repository: KnowledgeRepository, vectors: VectorRepository,
        embeddings: EmbeddingService, score_threshold: float,
    ):
        self.repository = repository
        self.vectors = vectors
        self.embeddings = embeddings
        self.score_threshold = score_threshold

    def index(self, doc: Document) -> None:
        revision = str(uuid4())
        inputs = self._embedding_inputs(doc)
        self.vectors.replace(doc.id, revision, (self.embeddings.embed(list(batch)) for batch in batched(inputs, 8)))
        self.repository.set_state(doc.id, revision=revision)

    def search(self, query: str, limit: int) -> list[Document]:
        if not any(char.isalnum() for char in query):
            return []
        try:
            vector, = self.embeddings.embed([f"task: search result | query: {query}"])
            hits = self.vectors.search(vector, limit, self.score_threshold)
        except BACKEND_ERRORS as exc:
            log.warning("Semantic search unavailable (%s)", type(exc).__name__)
            return []
        return self.repository.current_matches(hits)

    @staticmethod
    def _embedding_inputs(doc: Document):
        if doc.status not in SEARCHABLE:
            return
        title = f"title: {doc.filename} | text: "
        if doc.result:
            result = doc.result
            fields = (
                ("Invoice number", result.invoice_number), ("Invoice date", result.invoice_date),
                ("Supplier", result.supplier_name), ("Customer", result.customer_name),
                ("Subtotal", result.subtotal), ("Tax", result.tax), ("Total", result.total),
                ("Currency", result.currency),
            )
            metadata = "\n".join(f"{label}: {value}" for label, value in fields if value is not None)
            descriptions = "\n".join(item["description"] for item in result.line_items or [] if item.get("description"))
            for part in chunks(f"{metadata}\n{descriptions}"):
                yield title + part
        for part in chunks(doc.extracted_text or ""):
            yield title + part
