"""Exercise the host-run application with native llama-server and a Qdrant container."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine
from app.services.embedding_service import DIMENSIONS, MODEL
SEMANTIC_QUERY = "How do solar panels generate power?"
CORRECTION_QUERY = "Which invoice mentions protecting tissue samples at subzero temperatures?"


def request(url, *, method="GET", body=None, content_type="application/json", expected=200):
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    req = Request(url, data=body, method=method, headers={"Content-Type": content_type})
    try:
        with urlopen(req, timeout=12) as response:
            status, data = response.status, response.read()
    except HTTPError as error:
        status, data = error.code, error.read()
    assert status in (expected if isinstance(expected, tuple) else (expected,)), (url, status, data[:600])
    return json.loads(data) if data.startswith((b"{", b"[")) else data


def eventually(label, check, timeout=120):
    deadline = time.monotonic() + timeout
    while True:
        try:
            result = check()
            if result:
                return result
        except (AssertionError, URLError, TimeoutError) as error:
            result = error
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timed out checking {label}: {result}")
        time.sleep(2)


@contextmanager
def running(command, env=None):
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as log:
        process = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            yield
            if process.poll() is not None:
                raise RuntimeError(f"{command[0]} exited with status {process.returncode}")
        except Exception:
            log.seek(0)
            print("".join(log.readlines()[-25:]), file=sys.stderr)
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


class Workflow:
    def __init__(self, args):
        self.compose = ["docker", "compose", "-p", args.project]
        self.web = args.web.rstrip("/")
        self.documents = f"{args.api.rstrip('/')}/api/documents"
        self.llama = f"http://127.0.0.1:{args.llama_port}"
        self.qdrant = args.qdrant.rstrip("/")
        self.collection = f"{self.qdrant}/collections/{settings.qdrant_collection}"
        self.llama_command = [
            args.llama_server, "--model", args.model, "--alias", MODEL, "--embeddings",
            "--ctx-size", "4096", "--batch-size", "4096", "--ubatch-size", "4096",
            "--parallel", "1", "--host", "127.0.0.1", "--port", str(args.llama_port),
        ]
        self.case = uuid4().hex[:8]

    def indexer(self):
        return running(
            [sys.executable, "-m", "app.knowledge_worker"],
            {**os.environ, "LLAMA_SERVER_URL": self.llama, "QDRANT_URL": self.qdrant},
        )

    @contextmanager
    def stopped_qdrant(self):
        self.docker("stop", "qdrant")
        try:
            yield
        finally:
            self.docker("start", "qdrant")

    def docker(self, action, service):
        subprocess.run([*self.compose, action, service], check=True)

    def upload(self, name, content, expected=202):
        boundary = uuid4().hex
        header = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
            'Content-Type: application/octet-stream\r\n\r\n'
        )
        body = header.encode() + content + f"\r\n--{boundary}--\r\n".encode()
        return request(
            self.documents, method="POST", body=body,
            content_type=f"multipart/form-data; boundary={boundary}", expected=expected,
        )

    def detail(self, doc_id, status):
        def read():
            doc = request(f"{self.documents}/{doc_id}")
            return doc if doc["status"] == status else None
        return eventually(f"document {doc_id} status {status}", read)

    def search(self, query, limit=20):
        url = f"{self.documents}/search?{urlencode({'q': query, 'limit': limit})}"
        return [doc["id"] for doc in request(url)]

    def points(self, doc_id):
        data = request(f"{self.collection}/points/scroll", method="POST", body={
            "filter": {"must": [{"key": "document_id", "match": {"value": doc_id}}]},
            "limit": 100,
        }, expected=(200, 404))
        points = data.get("result", {}).get("points", []) if data.get("status") == "ok" else []
        return {point["id"]: point["payload"]["revision"] for point in points}

    def model_ready(self):
        eventually("llama-server readiness", lambda: request(f"{self.llama}/health"), timeout=360)

    def run(self):
        assert b'id="root"' in eventually("Vite web application", lambda: request(self.web))
        with running(self.llama_command):
            self.model_ready()
            data = request(f"{self.llama}/v1/embeddings", method="POST", body={
                "model": MODEL, "input": ["Unsloth model smoke check", SEMANTIC_QUERY],
            })
            assert data["model"] == MODEL
            assert [len(item["embedding"]) for item in data["data"]] == [DIMENSIONS, DIMENSIONS]
            print("Passed Vite availability, native model readiness and 768-dimensional embeddings", flush=True)
            solar_name, solar_id, reprocessed_points = self.check_indexing()
        self.check_outages(solar_name, solar_id, reprocessed_points)

    def check_indexing(self):
        solar_name = f"equipment-{self.case}.csv"
        solar_csv = (
            "Description\n" + "Mounting hardware and component specifications\n" * 36
            + (
                "Photovoltaic modules convert sunlight into electricity for buildings.\n"
                "Cells absorb photons and turn incoming radiation into electric current.\n"
            ) * 8
        ).encode()
        solar, = self.upload(solar_name, solar_csv)
        distractor, = self.upload(f"stationery-{self.case}.csv", b"Description\nPaper clips and envelopes\n")
        solar_id, other_id = solar["id"], distractor["id"]
        assert solar["status"] == distractor["status"] == "queued"
        self.detail(solar_id, "needs_review")
        self.detail(other_id, "needs_review")
        assert self.search(solar_name, limit=1) == [solar_id]
        assert solar_id not in self.search(SEMANTIC_QUERY)
        assert self.points(solar_id) == {}

        with self.indexer():
            eventually("backfilled semantic match", lambda: solar_id in self.search(SEMANTIC_QUERY))
            points = self.points(solar_id)
            assert len(points) > 1
            assert len(set(points.values())) == 1
            assert self.search(SEMANTIC_QUERY).count(solar_id) == 1
            assert other_id not in self.search(SEMANTIC_QUERY)
        print("Passed upload, extraction, keyword search, chunking, backfill and semantic retrieval", flush=True)

        corrected = request(f"{self.documents}/{solar_id}/result", method="PATCH", body={
            "invoice_number": f"KB-{self.case}",
            "line_items": [{"description": "Cryogenic preservation of biological specimens"}],
        })
        assert corrected["result"]["manually_corrected"]
        assert self.search(f"KB-{self.case}", limit=1) == [solar_id]
        assert solar_id not in self.search(SEMANTIC_QUERY)

        with self.indexer():
            eventually("corrected semantic match", lambda: solar_id in self.search(CORRECTION_QUERY))
            corrected_points = self.points(solar_id)
            assert len(set(corrected_points.values())) == 1
            assert set(points.values()).isdisjoint(corrected_points.values())

            request(f"{self.documents}/{solar_id}/reprocess", method="POST", expected=202)
            self.detail(solar_id, "needs_review")
            eventually("reprocessed semantic match", lambda: solar_id in self.search(SEMANTIC_QUERY))
            reprocessed_points = self.points(solar_id)
            assert set(reprocessed_points) == set(points)
            assert set(corrected_points.values()).isdisjoint(reprocessed_points.values())
            assert len(reprocessed_points) < len(corrected_points)
            assert solar_id not in self.search(CORRECTION_QUERY)
            print("Passed correction invalidation, reindexing and stale vector removal after reprocessing", flush=True)

            self.upload(f"invalid-{self.case}.txt", b"unsupported", expected=415)
            request(f"{self.documents}/search?q=%20", expected=422)
            request(f"{self.documents}/search?q=invoice&limit=0", expected=422)
            request(f"{self.documents}/search?{urlencode({'q': 'a' * 2049})}", expected=422)
            broken, = self.upload(f"broken-{self.case}.pdf", b"not a PDF")
            assert self.detail(broken["id"], "failed")["error"]
            assert self.points(broken["id"]) == {}
        print("Passed invalid upload, failed document and search validation cases", flush=True)
        return solar_name, solar_id, reprocessed_points

    def check_outages(self, solar_name, solar_id, reprocessed_points):
        with self.indexer():
            assert self.search(solar_name) == [solar_id]
            assert solar_id not in self.search(SEMANTIC_QUERY)
            backup, = self.upload(f"lighting-{self.case}.csv", b"Description\nLight emitting diodes\n")
            self.detail(backup["id"], "needs_review")
            assert self.points(backup["id"]) == {}

            def retry_scheduled():
                with engine.connect() as connection:
                    return connection.scalar(text(
                        "SELECT retry_at IS NOT NULL FROM knowledge_index WHERE document_id = :document_id"
                    ), {"document_id": backup["id"]})

            eventually("index retry recorded in PostgreSQL", retry_scheduled)
            with running(self.llama_command):
                self.model_ready()
                eventually("queued indexing after llama-server restart", lambda: self.points(backup["id"]))
                with self.stopped_qdrant():
                    assert self.search(solar_name) == [solar_id]
                    assert solar_id not in self.search(SEMANTIC_QUERY)
                eventually("persistent semantic search after Qdrant restart", lambda: solar_id in self.search(SEMANTIC_QUERY))
                assert self.points(solar_id) == reprocessed_points
        print("Passed keyword fallback, indexing retry and Qdrant persistence across restarts", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Dedicated Compose project whose Qdrant service the test can restart")
    parser.add_argument("--model", required=True, help=f"Path to {MODEL}.gguf")
    parser.add_argument("--llama-server", default="llama-server", help="Path to the native llama-server executable")
    parser.add_argument("--llama-port", type=int, default=8080)
    parser.add_argument("--web", default="http://localhost:5173")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--qdrant", default="http://localhost:6333")
    Workflow(parser.parse_args()).run()
