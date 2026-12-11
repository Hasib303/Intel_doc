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
| Backend | Python 3.12, FastAPI, and Uvicorn |
| Data access | SQLAlchemy 2.0 with psycopg2 and PostgreSQL 16 |
| API schemas | Pydantic v2 |
| File readers | PyMuPDF for PDFs, Tesseract and Pillow for OCR, pandas with openpyxl and xlrd for spreadsheets |
| Invoice extraction | Gemini when configured, with a regex fallback |
| Cross-document comparison | Gemini extraction and reporting, with invoice reconciliation in the backend |
| Search | PostgreSQL full-text search |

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

`DocumentService` writes original files to the upload directory, and `ProcessingService` reads them through `IngestionService`. `ComparisonService` reads stored document text through the same repository and calls Gemini through an injected client. Its [prompts](backend/app/prompts/document_comparison.py) cover invoice extraction and Markdown reporting.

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

### Dependency injection

[FastAPI's `Depends` providers](backend/app/core/container.py) open a database session for the request, pass it to `DocumentRepository`, and inject `DocumentService` into the handler. The session closes when the request dependency finishes.

The background entry point, `run_processing_job(document_id)`, creates its own session and builds `ProcessingService`. The container injects the same Gemini client configuration into single-document extraction and comparison. The job runs in the API process. [Database setup](backend/app/core/database.py) creates the engine and session factory. At startup, the app creates missing tables and ensures the full-text index exists.

### Data model

| Table | Relationship and contents |
| --- | --- |
| `documents` | One row per upload. Stores the original file path, metadata, status, page count, and extracted text. |
| `extracted_results` | At most one row per document. Stores invoice fields, line items as JSON, uncertain fields, and the manual-correction flag. |
| `validation_issues` | Zero or more rows per document. Stores the field, severity, and message for each issue. |
| `processing_events` | Zero or more rows per document. Stores timestamped stages, failures, corrections, and reprocessing requests. |

### Project layout

```text
.
├── docker-compose.yml                # Local PostgreSQL
├── backend/
│   ├── app/
│   │   ├── main.py                   # FastAPI entry point
│   │   ├── core/                     # Settings, dependency wiring, database setup
│   │   ├── handlers/documents.py     # Document routes
│   │   ├── services/
│   │   │   ├── document_service.py   # Upload, search, correction, reprocess
│   │   │   ├── processing_service.py # Background processing workflow
│   │   │   ├── ingestion_service.py  # Selects the reader by file type
│   │   │   ├── extraction_service.py # Gemini extraction and regex fallback
│   │   │   └── validation_service.py # Invoice validation rules
│   │   ├── llm_models/               # Gemini API client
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

Install Docker with Compose for PostgreSQL, Python 3.12 and Tesseract for the backend, and Node.js with npm for the frontend. Run FastAPI and Vite in separate local terminals.

### Start PostgreSQL

Start PostgreSQL from the repository root. The [Compose file](docker-compose.yml) publishes port `5432` and stores database files in the `pgdata` volume.

```bash
docker compose up -d db
docker compose exec -T db pg_isready -U postgres -d docintel
```

If you already have a PostgreSQL database, set `DATABASE_URL` to its connection URL and skip the Compose commands.

### Run the backend locally

Once PostgreSQL accepts connections, run these commands from the repository root. The backend defaults to `localhost:5432` with the Compose credentials. To set the connection explicitly, put `DATABASE_URL` in `backend/.env`.

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open [Swagger UI](http://localhost:8000/docs) once Uvicorn starts. With this working directory, the backend saves original files in `backend/uploads/`.

### Run the frontend locally

In another terminal, run these commands from the repository root.

```bash
cd frontend
npm ci
npm run dev
```

Open the [web app](http://localhost:5173).

## Configuration

The backend loads settings from `backend/.env` and gives process environment variables precedence. The frontend reads its API URL in [`frontend/src/api.js`](frontend/src/api.js).

| Variable | Default or behavior |
| --- | --- |
| `DATABASE_URL` | Defaults to `postgresql+psycopg2://postgres:postgres@localhost:5432/docintel`. |
| `UPLOAD_DIR` | Defaults to `./uploads`, relative to the backend's working directory. |
| `GEMINI_API_KEY` | Set in the backend environment or `backend/.env` to enable Gemini invoice extraction and document comparison. Single-document extraction falls back to regex if the key is missing or Gemini fails. |
| `GEMINI_MODEL` | Defaults to `gemini-3.8-flash`. Both workflows use this model. Choose a Gemini model that supports structured output. |
| `CORS_ORIGINS` | Defaults to `["http://localhost:5173"]`. Use a JSON array when setting it for the backend. |
| `VITE_API_URL` | Defaults to `http://localhost:8000/api/documents`. Include `/api/documents` in the base URL. |

## API reference

Successful responses use the Pydantic schemas declared on each route. See [Swagger UI](http://localhost:8000/docs) for the full request and response shapes.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Check whether the API is responding. |
| `POST /api/documents` | Upload files using the multipart field `files`. A supported, nonempty batch returns HTTP 202 and one summary per document. |
| `GET /api/documents` | List documents. Supports `status`, `limit` from 1 to 200, and nonnegative `offset`. |
| `POST /api/documents/compare` | Compare invoice records across processed documents and return structured findings and a Markdown report. |
| `GET /api/documents/{id}` | Get the status, extracted text, invoice result, validation issues, and events. |
| `GET /api/documents/search` | Search extracted text, filenames, invoice numbers, and supplier or customer names with `q`. Supports `limit` from 1 to 100. |
| `PATCH /api/documents/{id}/result` | Update invoice fields and rerun validation. Returns HTTP 409 while the document is queued or processing. |
| `POST /api/documents/{id}/reprocess` | Queue an existing document again. Returns HTTP 409 if it is already queued or processing. |

### Compare documents

Send 2 to 100 distinct `document_ids` for documents in `completed` or `needs_review` status.

```json
{"document_ids": ["7efa2ae2-7646-4729-861c-a57c981599c2", "cc47008b-3899-4190-ad43-d09fb1975bc2"]}
```

The backend sends the stored page and sheet text to Gemini for multi-invoice extraction. The source text includes all imported rows and excludes corrections stored separately in the single-invoice review result. The backend matches invoice numbers after trimming surrounding whitespace and ignoring case. Gemini writes the Markdown report from the findings.

| Response field | Contents |
| --- | --- |
| `documents` | Document IDs and filenames in selection order. |
| `matches` | Invoice numbers found exactly once in each selected document with matching values. |
| `differences` | Invoice numbers found in multiple documents with differing fields. Each item lists `differing_fields` and includes the records with the field values. Amounts are decimal strings. |
| `missing_records` | Invoice numbers absent from one or more selected documents, with `missing_document_ids`. A record can also have differences among the files that contain it. |
| `ambiguous_records` | Invoice numbers that occur more than once in a document. Each item includes the duplicate records for review. |
| `unkeyed_records` | Records without a readable invoice number. |
| `report_markdown` | Reviewer-facing summary of the findings. |

Each invoice record includes its document ID and source location. The endpoint returns `404` for unknown IDs, `409` for documents that cannot yet be compared, and `413` when the serialized document input exceeds 500,000 bytes. Missing Gemini configuration returns `503`. A failed or invalid Gemini response returns `502`, and a timeout returns `504`.

Run `python -m pytest -q` from `backend/`. Set `TEST_DATABASE_URL` to a PostgreSQL connection URL to include the API integration tests. Each test creates and drops its own schema.

## Where to make changes

| Change | Start here |
| --- | --- |
| Add a file format | Add the reader in [`processors/`](backend/app/processors/), then update the [ingestion dispatch](backend/app/services/ingestion_service.py), [upload allowlist](backend/app/core/config.py), and [file picker](frontend/src/App.jsx). |
| Change an invoice field | Check the [extractor](backend/app/services/extraction_service.py), [table model](backend/app/models/entities.py), [repository field list](backend/app/repositories/document_repository.py), [correction field list](backend/app/services/document_service.py), and [API schemas](backend/app/schemas/document.py). Update the [review form](frontend/src/App.jsx) if the field is editable. |
| Change a validation rule | Edit [`validation_service.py`](backend/app/services/validation_service.py) and its [unit tests](backend/tests/test_validation.py). Both processing and manual corrections use the service. |

## Known issues

- **Extraction.** Each file has one invoice result. Large files containing multiple invoices need segmentation. The fallback leaves line items empty and can misread invoice numbers or signed amounts.
- **Pending work.** Document comparison in the web app, semantic search, durable jobs, authentication, rate limiting, migrations, automated OCR coverage, a recorded walkthrough, and an AI-assistance disclosure.
