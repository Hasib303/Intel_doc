from collections.abc import Iterator
from uuid import UUID, uuid5

import httpx


class VectorRepository:
    def __init__(self, client: httpx.Client, url: str, collection: str, dimensions: int):
        self.client = client
        self.collection = f"{url.rstrip('/')}/collections/{collection}"
        self.dimensions = dimensions

    def ensure_collection(self) -> bool:
        response = self.client.get(self.collection)
        if response.status_code == 404:
            response = self.client.put(
                self.collection, json={"vectors": {"size": self.dimensions, "distance": "Cosine"}}
            )
            response.raise_for_status()
            return True
        response.raise_for_status()
        vectors = response.json()["result"]["config"]["params"]["vectors"]
        if vectors.get("size") != self.dimensions or vectors.get("distance") != "Cosine":
            raise ValueError("Qdrant collection has incompatible vector settings")
        return False

    def replace(self, doc_id: str, revision: str, batches: Iterator[list[list[float]]]) -> None:
        offset = 0
        for batch in batches:
            points = [
                {
                    "id": str(uuid5(UUID(doc_id), str(index))),
                    "vector": vector,
                    "payload": {"document_id": doc_id, "revision": revision},
                }
                for index, vector in enumerate(batch, offset)
            ]
            self.client.put(f"{self.collection}/points", params={"wait": "true"}, json={"points": points}).raise_for_status()
            offset += len(points)
        self.client.post(
            f"{self.collection}/points/delete",
            params={"wait": "true"},
            json={"filter": {
                "must": [{"key": "document_id", "match": {"value": doc_id}}],
                "must_not": [{"key": "revision", "match": {"value": revision}}],
            }},
        ).raise_for_status()

    def search(self, vector: list[float], limit: int, score_threshold: float) -> dict[str, str]:
        response = self.client.post(f"{self.collection}/points/query/groups", json={
            "query": vector,
            "group_by": "document_id",
            "group_size": 1,
            "limit": limit,
            "score_threshold": score_threshold,
            "with_payload": ["revision"],
        })
        if response.status_code == 404:
            return {}
        response.raise_for_status()
        return {
            group["id"]: group["hits"][0]["payload"]["revision"]
            for group in response.json()["result"]["groups"]
        }
