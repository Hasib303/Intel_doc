import math

import httpx

MODEL = "embeddinggemma-2-UD-Q4_K_XL"
DIMENSIONS = 768


class EmbeddingService:
    def __init__(self, client: httpx.Client, url: str):
        self.client = client
        self.url = f"{url.rstrip('/')}/v1/embeddings"

    def embed(self, inputs: list[str]) -> list[list[float]]:
        response = self.client.post(self.url, json={"model": MODEL, "input": inputs})
        response.raise_for_status()
        data = sorted(response.json()["data"], key=lambda item: item["index"])
        if [item["index"] for item in data] != list(range(len(inputs))):
            raise ValueError("llama-server returned unexpected embedding indexes")
        vectors = [item["embedding"] for item in data]
        for vector in vectors:
            if len(vector) != DIMENSIONS or not all(map(math.isfinite, vector)) or not any(vector):
                raise ValueError("llama-server returned an invalid embedding")
        return vectors
