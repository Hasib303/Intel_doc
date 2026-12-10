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
- [Where to make changes](#where-to-make-changes)
- [Known issues](#known-issues)

## Stack

| Concern | Choice |
| --- | --- |
| Frontend | React 18 and Vite |
| Backend | Python 3.12 in Docker, FastAPI, and Uvicorn |
| Data access | SQLAlchemy 2.0 with psycopg2 and PostgreSQL 16 with pgvector |
| API schemas | Pydantic v2 |
| File readers | PyMuPDF for PDFs, Tesseract and Pillow for OCR, pandas with openpyxl and xlrd for spreadsheets |
| Invoice extraction | Anthropic when configured, with a regex fallback |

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
               │     PostgreSQL + pgvector     │
               │  Tables mapped by ORM models  │
               └───────────────────────────────┘
```

Both services use the same repository. `DocumentService` writes original files to the upload directory, and `ProcessingService` reads them through `IngestionService`.

| Layer | What belongs there |
| --- | --- |
| [Handlers](backend/app/handlers/documents.py) | Routes under `/api/documents`, request inputs, HTTP responses, and background task scheduling. Handlers translate `DocumentError` into FastAPI errors with a `detail` field. |
| [Services](backend/app/services/) | `DocumentService` handles operations requested by users. `ProcessingService` coordinates the background job. Separate services handle file ingestion, invoice extraction, embeddings, and validation rules. |
| [Processors](backend/app/processors/) | Format-specific readers. They return text and a page or sheet count to `IngestionService`. The PDF reader uses OCR when a page has too little digital text. |
| [Repository](backend/app/repositories/document_repository.py) | Queries and writes for documents, results, issues, and history. It also implements duplicate lookup, full-text search, and vector similarity search. Write methods commit individually. |
| [API schemas](backend/app/schemas/document.py) | Pydantic models define the HTTP payloads. `ResultUpdate` validates corrections. `DocumentSummary` and `DocumentDetail` define responses. |
| [Database models](backend/app/models/entities.py) | SQLAlchemy models map documents, invoice results, validation issues, and processing events to PostgreSQL tables. |

### Request lifecycle

1. `App.jsx` passes the selected files to `api.upload()`. The API client posts multipart form data to `POST /api/documents`.
2. The upload handler calls `DocumentService.register_upload()` for each file. The service checks the file, saves it to disk, and creates a `queued` record. The handler schedules a background task for each document ID and returns HTTP 202.
3. `ProcessingService` marks the document `processing`, extracts and stores the text and its embedding, then extracts invoice fields. It checks for duplicates, runs validation, and saves the result, issues, and processing events.
4. The frontend polls the API while the document is queued or processing. The detail view shows the final status, invoice fields, issues, and history. Saving corrections calls the API to update the result and rerun validation.

The final status is `completed` when validation finds no issues, `needs_review` when it finds issues, or `failed` when processing raises an error.

### Dependency injection

[FastAPI's `Depends` providers](backend/app/core/container.py) open a database session for the request, pass it to `DocumentRepository`, and inject `DocumentService` into the handler. The session closes when the request dependency finishes.

The background entry point, `run_processing_job(document_id)`, creates its own session and builds `ProcessingService`. The job runs in the API process. [Database setup](backend/app/core/database.py) creates the engine and session factory. At startup, the app enables pgvector and creates missing tables.

### Data model

| Table | Relationship and contents |
| --- | --- |
| `documents` | One row per upload. Stores the original file path, metadata, status, page count, extracted text, and embedding. |
| `extracted_results` | At most one row per document. Stores invoice fields, line items as JSON, uncertain fields, and the manual-correction flag. |
| `validation_issues` | Zero or more rows per document. Stores the field, severity, and message for each issue. |
| `processing_events` | Zero or more rows per document. Stores timestamped stages, failures, corrections, and reprocessing requests. |

### Project layout

```text
.
├── docker-compose.yml                # Local API and database
├── backend/
│   ├── Dockerfile                    # Python, Tesseract, and Uvicorn
│   ├── app/
│   │   ├── main.py                   # FastAPI entry point
│   │   ├── core/                     # Settings, dependency wiring, database setup
│   │   ├── handlers/documents.py     # Document routes
│   │   ├── services/
│   │   │   ├── document_service.py   # Upload, search, correction, reprocess
│   │   │   ├── processing_service.py # Background processing workflow
│   │   │   ├── ingestion_service.py  # Selects the reader by file type
│   │   │   ├── extraction_service.py # Anthropic prompt and regex fallback
│   │   │   ├── validation_service.py # Invoice validation rules
│   │   │   └── embedding_service.py  # Search vectors
│   │   ├── processors/               # PDF, image, and spreadsheet readers
│   │   ├── repositories/             # DocumentRepository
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

Install Docker with Compose and Node.js with npm. The [Compose file](docker-compose.yml) runs PostgreSQL and the API. Vite runs the frontend separately.

**Fresh database startup is currently blocked by a `REGCONFIG` error.** See [Known issues](#known-issues) for the affected index.

1. Start the API and database from the repository root.

   ```bash
   docker compose up --build
   ```

2. In a second terminal, start the frontend from the repository root.

   ```bash
   cd frontend
   npm ci
   npm run dev
   ```

3. Open the [web app](http://localhost:5173) to upload a document. Open [Swagger UI](http://localhost:8000/docs) to call the API directly.

### Run the backend outside Docker

Install Python 3.12 and Tesseract, and start PostgreSQL with pgvector. From the repository root, run the backend in a virtual environment.

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

## Configuration

The backend reads environment variables through [`backend/app/core/config.py`](backend/app/core/config.py). The frontend reads its API URL in [`frontend/src/api.js`](frontend/src/api.js).

| Variable | Default or behavior |
| --- | --- |
| `DATABASE_URL` | Local connections use PostgreSQL on `localhost:5432` with the `docintel` database. Compose sets the host to `db`. |
| `UPLOAD_DIR` | `./uploads`, relative to the backend's working directory. Compose mounts a volume at `/app/uploads`. |
| `ANTHROPIC_API_KEY` | Optional. Export it before starting the backend to enable Anthropic extraction. An empty key selects the regex fallback. |
| `LLM_MODEL` | Sets the Anthropic model for a backend run directly. The provided Compose file passes the API key and uses the backend's default model. |
| `CORS_ORIGINS` | Defaults to `["http://localhost:5173"]`. Use a JSON array when setting it for the backend. |
| `VITE_API_URL` | Defaults to `http://localhost:8000/api/documents`. Include `/api/documents` in the base URL. |

## API reference

Successful responses use the Pydantic schemas declared on each route. See [Swagger UI](http://localhost:8000/docs) for the full request and response shapes.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Check whether the API is responding. |
| `POST /api/documents` | Upload files using the multipart field `files`. Returns one summary per accepted document. |
| `GET /api/documents` | List documents. Supports `status`, `limit`, and `offset`. |
| `GET /api/documents/{id}` | Get the status, extracted text, invoice result, validation issues, and events. |
| `GET /api/documents/search` | Search with `q` and `mode=keyword` or `mode=semantic`. |
| `PATCH /api/documents/{id}/result` | Update invoice fields and rerun validation. |
| `POST /api/documents/{id}/reprocess` | Queue an existing document again. Returns HTTP 409 if it is already queued or processing. |

## Where to make changes

| Change | Start here |
| --- | --- |
| Add a file format | Add the reader in [`processors/`](backend/app/processors/), then update the [ingestion dispatch](backend/app/services/ingestion_service.py), [upload allowlist](backend/app/core/config.py), and [file picker](frontend/src/App.jsx). |
| Change an invoice field | Check the [extractor](backend/app/services/extraction_service.py), [table model](backend/app/models/entities.py), [repository field list](backend/app/repositories/document_repository.py), [correction field list](backend/app/services/document_service.py), and [API schemas](backend/app/schemas/document.py). Update the [review form](frontend/src/App.jsx) if the field is editable. |
| Change a validation rule | Edit [`validation_service.py`](backend/app/services/validation_service.py) and its [unit tests](backend/tests/test_validation.py). Both processing and manual corrections use the service. |

## Known issues

- **Fresh database startup.** SQLAlchemy fails to render the `english` text-search configuration while creating the [full-text index](backend/app/models/entities.py#L72). FastAPI exits during startup.
- **Batch upload.** If a later file fails validation, the route can return an error and leave earlier files queued without a running task.
- **Extraction and search.** Each file has one invoice result. Large files containing multiple invoices need segmentation. The fallback leaves line items empty and can misread invoice numbers or signed amounts. The `semantic` mode ranks hashed word overlap.
- **Pending work.** PDF-to-PDF and PDF-to-Excel reconciliation, durable jobs, authentication, rate limiting, migrations, automated API and OCR coverage, a recorded walkthrough, and an AI-assistance disclosure.
