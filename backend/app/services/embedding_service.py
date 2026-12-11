from functools import cache
from threading import Lock

import numpy as np
from fastembed import TextEmbedding

from app.core.config import EMBEDDING_DIMENSION

MODEL_NAME = "BAAI/bge-small-en-v1.5"
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 200
_model_lock = Lock()


@cache
def _load_model() -> TextEmbedding:
    return TextEmbedding(model_name=MODEL_NAME)


def _model() -> TextEmbedding:
    with _model_lock:
        return _load_model()


class EmbeddingService:
    def embed_document(self, text: str) -> list[float]:
        text = " ".join(text.split())
        chunks = (
            text[start:start + CHUNK_SIZE]
            for start in range(0, max(1, len(text) - CHUNK_OVERLAP), CHUNK_SIZE - CHUNK_OVERLAP)
        )
        # Pool passages into one vector so the search still returns one hit per document.
        vector = np.zeros(EMBEDDING_DIMENSION, dtype=np.float32)
        for passage in _model().passage_embed(chunks):
            vector += passage
        return (vector / np.linalg.norm(vector)).tolist()

    def embed_query(self, text: str) -> list[float]:
        return next(_model().query_embed(text)).tolist()
