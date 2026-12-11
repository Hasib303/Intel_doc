# DocIntel

DocIntel extracts invoice data from PDFs, images, Excel workbooks, and CSV files. Use the web app to upload documents, review validation issues, correct invoice fields, and search previous results.

## Table of contents

- [Stack](#stack)
- [Architecture](#architecture)
  - [Layers](#layers)
  - [Request lifecycle](#request-lifecycle)
  - [Dependency injection](#dependency-injection)
  - [Data model](#data-model)
  - [Project layout](#project-layout)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Test the running stack](#test-the-running-stack)
- [Where to make changes](#where-to-make-changes)
- [Known issues](#known-issues)

## Stack

| Concern | Choice |
| --- | --- |
| Frontend | React 18 and Vite |
| Backend | Python 3.12, FastAPI, and Uvicorn |
| Data access | SQLAlchemy 2.0 with psycopg2 and PostgreSQL 16 |
| API schemas | Pydantic v2 |
| File readers | PyMuPDF for PDFs, Tesseract and Pillow for OCR, pandas with openpyxl and xlrd for spreadsheets |
| Invoice extraction | Anthropic when configured, with a regex fallback |
| Search | PostgreSQL keyword search, llama-server embeddings, and Qdrant vector search |

## Architecture

### Layers

```text
               ┌───────────────────────────────┐
               │        React frontend         │
               │     App.jsx calls api.js      │
               └───────────────────────────────┘
                               │
                               ▼
               ┌───────────────────────────────┐
               │       FastAPI handlers        │
               │     HTTP and API schemas      │
               └───────────────────────────────┘
                               │
              ┌────────────────┴────────────────┐
              ▼                                 ▼
 ┌─────────────────────────┐       ┌─────────────────────────┐
 │     DocumentService     │       │    ProcessingService    │
 │    Request workflow     │       │     Background job      │
 └─────────────────────────┘       └─────────────────────────┘
              │                                 │
              └────────────────┬────────────────┘
                               │
                               ▼
               ┌───────────────────────────────┐
               │      DocumentRepository       │
               │ SQLAlchemy queries and writes │
               └───────────────────────────────┘
                               │
                               ▼
               ┌───────────────────────────────┐
               │          PostgreSQL           │
               │  Tables mapped by ORM models  │
               └───────────────────────────────┘
```

Both services use the same repository. `DocumentService` writes original files to the upload directory, and `ProcessingService` reads them through `IngestionService`.

| Layer | What belongs there |
| --- | --- |
| [Handlers](backend/app/handlers/documents.py) | Routes under `/api/documents`, request inputs, HTTP responses, and background task scheduling. Handlers translate `DocumentError` into FastAPI errors with a `detail` field. |
| [Services](backend/app/services/) | `DocumentService` handles operations requested by users. `ProcessingService` coordinates the background job. Separate services handle file ingestion, invoice extraction, and validation rules. |
| [Processors](backend/app/processors/) | Format-specific readers. They return text and a page or sheet count to `IngestionService`. The PDF reader uses OCR when a page has too little digital text. |
| [Repository](backend/app/repositories/document_repository.py) | Queries and writes for documents, results, issues, and history. It also implements duplicate lookup and keyword search. Each upload batch, correction, and requeue is saved in one transaction. |
| [API schemas](backend/app/schemas/document.py) | Pydantic models define the HTTP payloads. `ResultUpdate` validates corrections. `DocumentSummary` and `DocumentDetail` define responses. |
| [Database models](backend/app/models/entities.py) | SQLAlchemy models map documents, invoice results, validation issues, and processing events to PostgreSQL tables. |

### Request lifecycle

1. `App.jsx` passes the selected files to `api.upload()`. The API client posts multipart form data to `POST /api/documents`.
2. The upload handler calls `DocumentService.register_uploads()`. The service validates the batch before saving the files and creating the `queued` records. The handler schedules a background task for each accepted document and returns HTTP 202.
3. `ProcessingService` marks the document `processing`, stores its text, and extracts invoice fields. It checks for duplicates, runs validation, and saves the result, issues, and processing events.
4. The frontend polls the API while the document is queued or processing. The detail view shows the final status, invoice fields, issues, and history. Saving corrections calls the API to update the result and rerun validation.

The final status is `completed` when validation finds no issues, `needs_review` when it finds issues, or `failed` when processing raises an error.

### Knowledge base

PostgreSQL stores the extracted text and invoice fields. The indexer reads finished documents, including earlier uploads, and sends overlapping text chunks and invoice metadata to llama-server. It stores the 768-dimensional embeddings in Qdrant. The model is [Unsloth EmbeddingGemma 2 UD-Q4_K_XL](https://huggingface.co/unsloth/embeddinggemma-2-GGUF/blob/main/embeddinggemma-2-UD-Q4_K_XL.gguf).

Search returns keyword matches first, followed by semantic matches ranked by the best chunk per document. PostgreSQL checks each indexed revision before serving results. Corrections and reprocessing invalidate the previous revision and queue the updated document for indexing. Search falls back to keyword matches while llama-server or Qdrant is unavailable. The indexer retries failed writes.

### Dependency injection

[FastAPI's `Depends` providers](backend/app/core/container.py) open a database session for the request, pass it to `DocumentRepository`, and inject `DocumentService` into the handler. The session closes when the request dependency finishes.

The background entry point, `run_processing_job(document_id)`, creates its own session and builds `ProcessingService`. The job runs in the API process. [Database setup](backend/app/core/database.py) creates the engine and session factory. At startup, the app creates missing tables and ensures the full-text index exists.

### Data model

| Table | Relationship and contents |
| --- | --- |
| `documents` | One row per upload. Stores the original file path, metadata, status, page count, and extracted text. |
| `extracted_results` | At most one row per document. Stores invoice fields, line items as JSON, uncertain fields, and the manual-correction flag. |
| `validation_issues` | Zero or more rows per document. Stores the field, severity, and message for each issue. |
| `processing_events` | Zero or more rows per document. Stores timestamped stages, failures, corrections, and reprocessing requests. |
| `knowledge_index` | Tracks the indexed revision or the next retry time for each document. |

### Project layout

```text
.
├── docker-compose.yml                # Local app, PostgreSQL, llama-server, and Qdrant
├── backend/
│   ├── app/
│   │   ├── main.py                   # FastAPI entry point
│   │   ├── knowledge_worker.py       # Background knowledge indexing
│   │   ├── core/                     # Settings, dependency wiring, database setup
│   │   ├── handlers/documents.py     # Document routes
│   │   ├── services/
│   │   │   ├── document_service.py   # Upload, search, correction, reprocess
│   │   │   ├── processing_service.py # Background processing workflow
│   │   │   ├── ingestion_service.py  # Selects the reader by file type
│   │   │   ├── extraction_service.py # Anthropic prompt and regex fallback
│   │   │   └── validation_service.py # Invoice validation rules
│   │   ├── processors/               # PDF, image, and spreadsheet readers
│   │   ├── repositories/             # PostgreSQL and Qdrant access
│   │   ├── models/entities.py        # SQLAlchemy tables
│   │   └── schemas/document.py       # Pydantic API schemas
│   ├── tests/                        # Parser, extraction, and validation tests
│   └── eval/evaluate.py              # Labeled dataset evaluation
└── frontend/
    ├── vite.config.js                # Vite and React plugin setup
    └── src/
        ├── main.jsx                  # React entry point
        ├── App.jsx                   # Document list, upload, search, and detail view
        ├── api.js                    # HTTP client for the document API
        └── styles.css                # App styles
```

## Getting started

### Run the stack with Docker

Install Docker with Compose, then start the stack from the repository root.

```bash
docker compose up -d --build
```

Open [DocIntel](http://localhost:5173) or [Swagger UI](http://localhost:8000/docs). On the first run, llama-server downloads the model into the `model-cache` volume. Check `curl -fsS http://localhost:8080/health` for model readiness. Indexing runs in the background, so newly processed files can appear in keyword search before semantic search.

Use `POSTGRES_PORT`, `LLAMA_PORT`, `QDRANT_PORT`, `API_PORT`, or `WEB_PORT` to change a published port if it is already in use. Compose keeps uploaded files, PostgreSQL data, the model cache, and Qdrant data in named volumes.

### Run the API and frontend on the host

Start the dependencies with Docker, then install and run the backend with Python 3.12 and Tesseract available on the host.

```bash
docker compose up -d db llama-server qdrant
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export LLAMA_SERVER_URL=http://localhost:8080 QDRANT_URL=http://localhost:6333
python -m uvicorn app.main:app --reload
```

Run the indexer in a second terminal from `backend/`, in the same virtual environment and with the same settings. You can save the URLs in `backend/.env` for both processes.

```bash
python -m app.knowledge_worker
```

Run `npm ci` and `npm run dev` from `frontend/` to start the web app. Set `API_PROXY_TARGET` if the API uses a different port.

## Configuration

The backend loads settings from `backend/.env` and gives process environment variables precedence. The frontend reads its API URL in [`frontend/src/api.js`](frontend/src/api.js).

| Variable | Default or behavior |
| --- | --- |
| `DATABASE_URL` | Defaults to `postgresql+psycopg2://postgres:postgres@localhost:5432/docintel`. |
| `UPLOAD_DIR` | Defaults to `./uploads`, relative to the backend's working directory. |
| `ANTHROPIC_API_KEY` | Optional. Export it before starting the backend to enable Anthropic extraction. An empty key selects the regex fallback. |
| `LLM_MODEL` | Overrides the Anthropic model used by the backend. |
| `CORS_ORIGINS` | Defaults to `["http://localhost:5173"]`. Use a JSON array when setting it for the backend. |
| `LLAMA_SERVER_URL` | Base URL for llama-server. Set both this and `QDRANT_URL` to enable semantic search. Compose sets both. |
| `QDRANT_URL` | Base URL for Qdrant. Use the same URL and collection in the API and the indexer. |
| `QDRANT_COLLECTION` | Defaults to `docintel_embeddinggemma_2_q4_k_xl_v1`. Use a dedicated collection for each DocIntel database. |
| `SEMANTIC_SCORE_THRESHOLD` | Minimum cosine similarity for semantic matches. Defaults to `0.6`. |
| `VITE_API_URL` | Defaults to the same-origin `/api/documents`. Vite proxies API requests to `API_PROXY_TARGET`, which defaults to `http://localhost:8000`. |

## API reference

Successful responses use the Pydantic schemas declared on each route. See [Swagger UI](http://localhost:8000/docs) for the full request and response shapes.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Check whether the API is responding. |
| `POST /api/documents` | Upload files using the multipart field `files`. A supported, nonempty batch returns HTTP 202 and one summary per document. |
| `GET /api/documents` | List documents. Supports `status`, `limit` from 1 to 200, and nonnegative `offset`. |
| `GET /api/documents/{id}` | Get the status, extracted text, invoice result, validation issues, and events. |
| `GET /api/documents/search` | Search documents by keyword and meaning. Supply `q` up to 2,048 characters and `limit` from 1 to 100. |
| `PATCH /api/documents/{id}/result` | Update invoice fields and rerun validation. Returns HTTP 409 while the document is queued or processing. |
| `POST /api/documents/{id}/reprocess` | Queue an existing document again. Returns HTTP 409 if it is already queued or processing. |

## Test the running stack

Run `python -m pytest -q` from `backend/`. Set `TEST_DATABASE_URL` to a PostgreSQL connection URL to include the API integration tests. Each test creates and drops its own schema.

Use a dedicated Compose project for the workflow test. It uploads sample files and restarts the indexer, llama-server, and Qdrant. The API requests go through the same Vite proxy the browser uses.

```bash
export POSTGRES_PORT=55432 LLAMA_PORT=58080 QDRANT_PORT=56333 API_PORT=58000 WEB_PORT=55173
docker compose -p docintel-kb-workflow up -d --build
python3.12 backend/tests/workflow_knowledge.py --project docintel-kb-workflow --web http://localhost:55173 --llama http://localhost:58080 --qdrant http://localhost:56333
docker compose -p docintel-kb-workflow down
```

## Where to make changes

| Change | Start here |
| --- | --- |
| Add a file format | Add the reader in [`processors/`](backend/app/processors/), then update the [ingestion dispatch](backend/app/services/ingestion_service.py), [upload allowlist](backend/app/core/config.py), and [file picker](frontend/src/App.jsx). |
| Change an invoice field | Check the [extractor](backend/app/services/extraction_service.py), [table model](backend/app/models/entities.py), [repository field list](backend/app/repositories/document_repository.py), [correction field list](backend/app/services/document_service.py), and [API schemas](backend/app/schemas/document.py). Update the [review form](frontend/src/App.jsx) if the field is editable. |
| Change a validation rule | Edit [`validation_service.py`](backend/app/services/validation_service.py) and its [unit tests](backend/tests/test_validation.py). Both processing and manual corrections use the service. |

## Known issues

- **Extraction.** Each file has one invoice result. Large files containing multiple invoices need segmentation. The fallback leaves line items empty and can misread invoice numbers or signed amounts.
- **Pending work.** PDF-to-PDF and PDF-to-Excel reconciliation, durable document processing jobs, authentication, rate limiting, migrations, automated OCR coverage, a recorded walkthrough, and an AI-assistance disclosure.
