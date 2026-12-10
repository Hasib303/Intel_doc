import hashlib
import re

import numpy as np

from app.core.config import settings


class EmbeddingService:
    """Dependency-free hashed bag-of-words embedding. Swap for sentence-transformers/an
    embeddings API by keeping the same `embed(text) -> list[float]` contract."""

    def embed(self, text: str) -> list[float]:
        vec = np.zeros(settings.embedding_dim, dtype=np.float32)
        for tok in re.findall(r"[a-z0-9]+", text.lower()[:50000]):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            vec[h % settings.embedding_dim] += 1.0 if (h >> 64) & 1 else -1.0
        n = np.linalg.norm(vec)
        return (vec / n).tolist() if n else vec.tolist()
