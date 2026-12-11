import os
from pathlib import Path
from uuid import uuid4

import fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema
from starlette.concurrency import run_in_threadpool

from app.core import container, database
from app.core.config import settings
from app.main import app
from app.models.entities import ExtractedResult
from app.workers.document_worker import _process_document


DOCUMENTS = "/api/documents"
CSV = b"Description,Quantity,Unit price,Amount\nHydraulic couplings,2,5,10\n"


class InlineJobs:
    async def process(self, *doc_ids):
        for doc_id in doc_ids:
            await run_in_threadpool(_process_document, doc_id)

    async def index(self, *doc_ids):
        pass


@pytest.fixture
def client(monkeypatch, tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run the PostgreSQL API tests")

    schema = f"docintel_test_{uuid4().hex}"
    admin = create_engine(url)
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(container, "SessionLocal", sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setitem(app.dependency_overrides, container.get_job_queue, InlineJobs)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()


@pytest.mark.parametrize(("url", "params"), [
    (DOCUMENTS, {"limit": -1}),
    (DOCUMENTS, {"offset": -1}),
    (DOCUMENTS, {"status": "unknown"}),
    (f"{DOCUMENTS}/search", {"q": "  "}),
    (f"{DOCUMENTS}/search", {"q": "invoice", "limit": 0}),
])
def test_invalid_list_and_search_parameters_return_422(url, params):
    assert TestClient(app).get(url, params=params).status_code == 422


def test_upload_list_detail_search_and_correct(client):
    upload = client.post(DOCUMENTS, files=[
        ("files", ("invoice-a.csv", CSV, "text/csv")),
        ("files", ("invoice-b.csv", b"Description,Amount\nWashers,5\n", "text/csv")),
    ])
    assert upload.status_code == 202
    first, second = upload.json()
    assert first["status"] == second["status"] == "queued"

    response = client.get(DOCUMENTS, params={"status": "needs_review"})
    assert {item["id"] for item in response.json()} == {first["id"], second["id"]}
    page_one = client.get(DOCUMENTS, params={"limit": 1}).json()
    page_two = client.get(DOCUMENTS, params={"limit": 1, "offset": 1}).json()
    assert len(page_one) == len(page_two) == 1
    assert {page_one[0]["id"], page_two[0]["id"]} == {first["id"], second["id"]}

    path = f"{DOCUMENTS}/{first['id']}"
    detail = client.get(path).json()
    assert detail["status"] == "needs_review"
    assert detail["result"] is not None
    assert "Hydraulic couplings" in detail["extracted_text"]
    assert detail["issues"]
    assert [event["stage"] for event in detail["events"]] == ["ingest", "extract", "done"]

    with database.engine.begin() as connection:
        connection.execute(
            update(ExtractedResult).where(ExtractedResult.document_id == first["id"]).values(line_items=None)
        )
    assert client.get(path).json()["result"]["line_items"] == []

    for query in (" coupling ", "invoice-a.csv"):
        response = client.get(f"{DOCUMENTS}/search", params={"q": query})
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [first["id"]]
    assert client.get(f"{DOCUMENTS}/search", params={"q": "%"}).json() == []

    assert client.patch(f"{path}/result", json={"invoice_number": "X" * 101}).status_code == 422
    assert client.patch(f"{path}/result", json={"total": "1.001"}).status_code == 422
    assert client.patch(f"{path}/result", json={}).status_code == 422
    response = client.patch(f"{path}/result", json={
        "invoice_number": "INV-101",
        "invoice_date": "2026-12-11",
        "supplier_name": "Acme Components",
        "customer_name": "Example Industries",
        "subtotal": "10.00",
        "tax": "1.00",
        "total": "11.00",
        "currency": "USD",
        "line_items": None,
    })
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["status"] == "completed"
    assert updated["issues"] == []
    assert updated["result"]["manually_corrected"]
    assert updated["result"]["line_items"] == []
    assert updated["events"][-1]["stage"] == "correction"
    for query in ("INV-101", "Acme Components", "Example Industries"):
        assert [item["id"] for item in client.get(f"{DOCUMENTS}/search", params={"q": query}).json()] == [first["id"]]


def test_keyword_search_prefers_exact_invoice_number_and_filename(client):
    for filename, invoice_number in (
        ("INV-101.csv", "INV-101"),
        ("bundle-INV-101.csv", "INV-101-B"),
    ):
        upload = client.post(DOCUMENTS, files=[("files", (filename, CSV, "text/csv"))])
        assert upload.status_code == 202
        document_id = upload.json()[0]["id"]
        correction = client.patch(f"{DOCUMENTS}/{document_id}/result", json={"invoice_number": invoice_number})
        assert correction.status_code == 200

    for query in ("inv-101", "inv-101.csv"):
        response = client.get(f"{DOCUMENTS}/search", params={"q": query, "limit": 1})
        assert response.status_code == 200
        assert [doc["filename"] for doc in response.json()] == ["INV-101.csv"]


@pytest.mark.parametrize(("filename", "content", "status"), [
    ("invalid.txt", b"unsupported", 415),
    ("empty.csv", b"", 400),
    ("large.csv", b"x" * (1024 * 1024 + 1), 413),
])
def test_invalid_batch_has_no_side_effects(client, monkeypatch, filename, content, status):
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    response = client.post(DOCUMENTS, files=[
        ("files", ("invoice.csv", CSV, "text/csv")),
        ("files", (filename, content, "application/octet-stream")),
    ])
    assert response.status_code == status
    assert client.get(DOCUMENTS).json() == []
    assert list(Path(settings.upload_dir).glob("*")) == []


def test_failed_registration_removes_saved_files(client):
    with database.engine.begin() as connection:
        connection.execute(text("ALTER TABLE documents ADD CHECK (filename <> 'rejected.csv')"))
    with pytest.raises(IntegrityError):
        client.post(DOCUMENTS, files=[
            ("files", ("invoice.csv", CSV, "text/csv")),
            ("files", ("rejected.csv", CSV, "text/csv")),
        ])
    assert client.get(DOCUMENTS).json() == []
    assert list(Path(settings.upload_dir).glob("*")) == []


def test_failed_correction_rolls_back_result_and_status(client):
    upload = client.post(DOCUMENTS, files={"files": ("invoice.csv", CSV, "text/csv")})
    path = f"{DOCUMENTS}/{upload.json()[0]['id']}"
    original = client.get(path).json()

    with database.engine.begin() as connection:
        connection.execute(text("ALTER TABLE processing_events ADD CHECK (stage <> 'correction')"))
    with pytest.raises(IntegrityError):
        client.patch(f"{path}/result", json={"invoice_number": "INV-101"})

    assert client.get(path).json() == original


def test_failed_document_can_be_reprocessed(client):
    response = client.post(DOCUMENTS, files={"files": ("broken.pdf", b"not a PDF", "application/pdf")})
    assert response.status_code == 202
    path = f"{DOCUMENTS}/{response.json()[0]['id']}"
    failed = client.get(path).json()
    assert failed["status"] == "failed"
    assert failed["error"]

    stored_file, = Path(settings.upload_dir).glob("*.pdf")
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "Invoice number: RETRY-123\nReplacement document for a successful retry.")
        pdf.save(stored_file)

    retry = client.post(f"{path}/reprocess")
    assert retry.status_code == 202
    assert retry.json()["status"] == "queued"
    assert retry.json()["error"] is None
    updated = client.get(path).json()
    assert updated["status"] == "needs_review"
    assert updated["result"]["invoice_number"] == "RETRY-123"
    assert [event["stage"] for event in updated["events"]] == [
        "ingest", "failed", "reprocess", "ingest", "extract", "done",
    ]


def test_active_document_conflicts_and_unknown_document_returns_404(client, monkeypatch):
    async def leave_queued(self, *doc_ids):
        pass

    monkeypatch.setattr(InlineJobs, "process", leave_queued)
    upload = client.post(DOCUMENTS, files={"files": ("invoice.csv", CSV, "text/csv")})
    path = f"{DOCUMENTS}/{upload.json()[0]['id']}"
    assert client.get(path).json()["status"] == "queued"
    assert client.post(f"{path}/reprocess").status_code == 409
    assert client.patch(f"{path}/result", json={"invoice_number": "INV-101"}).status_code == 409

    missing = f"{DOCUMENTS}/{uuid4()}"
    assert client.get(missing).status_code == 404
    assert client.post(f"{missing}/reprocess").status_code == 404
    assert client.patch(f"{missing}/result", json={"invoice_number": "INV-101"}).status_code == 404
