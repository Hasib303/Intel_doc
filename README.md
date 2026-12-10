# AI-Powered Document Intelligence System

FastAPI + React + PostgreSQL (pgvector). Layered, dependency-injected architecture.

## Architecture
```
React UI ──HTTP──> handlers/   (routes, HTTP errors only)
                      │ Depends()
                   services/   (business logic: document, processing, ingestion, extraction, validation, embedding)
                      │
                   repositories/  (ALL SQL lives here)
                      │
                   models/     (SQLAlchemy entities)  ──> PostgreSQL + pgvector
processors/  = pure file readers (pdf / image-OCR / spreadsheet) used by ingestion_service
core/container.py = DI wiring (get_db -> repository -> services -> handlers)
```
Pipeline (background task): ingest (digital PDF text -> OCR fallback per page; images via Tesseract; XLSX/XLS/CSV via pandas)
-> embed -> LLM extraction (null for unknowns, `uncertain_fields`) -> validation -> `completed` | `needs_review` | `failed`.

## Schema
- `documents` (metadata, status, extracted_text, embedding vector, GIN full-text index)
- `extracted_results` (1:1 invoice fields, line_items JSON, uncertain_fields, manually_corrected)
- `validation_issues` (code, field, severity, message)
- `processing_events` (stage history)

## Run
```bash
export ANTHROPIC_API_KEY=sk-...   # optional; without it a regex fallback is used
docker compose up --build         # API at :8000/docs
cd frontend && npm install && npm run dev   # UI at :5173
```
Local backend: install `tesseract-ocr`, `pip install -r backend/requirements.txt`, `uvicorn app.main:app --reload` (from `backend/`).

## API
`POST /api/documents` (multi-file) · `GET /api/documents?status=` · `GET /api/documents/{id}` ·
`GET /api/documents/search?q=&mode=keyword|semantic` · `PATCH /api/documents/{id}/result` · `POST /api/documents/{id}/reprocess`

## Tests & evaluation
`cd backend && pytest` · `python -m eval.evaluate eval/dataset` (put files + labels.json in `eval/dataset`; reports accuracy, avg time, success/failure rate). Report only numbers you actually measure.

## Known gaps / next steps (be honest about these in your submission)
- Background jobs use FastAPI BackgroundTasks; for scale swap `run_processing_job` for Celery/RQ + Redis (only the container/handler call site changes).
- Embeddings are hashed bag-of-words (swap `EmbeddingService` for a real embedding model).
- One invoice per document; 1000-page PDFs need page-range chunking into multiple invoices.
- PDF↔PDF and PDF↔Excel cross-verification: add a `CrossCheckService` comparing `extracted_results` across documents.
- Add auth (JWT), rate limiting, Alembic migrations, and API tests with a test DB.
- Add the architecture diagram image, walkthrough video, AI-prompt/AI-assistance disclosure for deliverables.
