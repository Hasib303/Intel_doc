# DocIntel

DocIntel extracts invoice data from PDFs, images, Excel workbooks, and CSV files. Use the web app to upload documents, review validation issues, correct invoice fields, and search previous results.

## Table of contents

- [User guide](docs/users_guide.md)
- [Stack](#stack)
- [Architecture](#architecture)
  - [Layers](#layers)
  - [Request lifecycle](#request-lifecycle)
  - [Dependency injection](#dependency-injection)
  - [Data model](#data-model)
  - [Project layout](#project-layout)
- [Getting started](#getting-started)
- [Testing](#testing)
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
| Invoice extraction | Anthropic when configured, with a regex fallback |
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
│   │   │   ├── extraction_service.py # Anthropic prompt and regex fallback
│   │   │   └── validation_service.py # Invoice validation rules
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

## Testing

### Verify the frontend in your browser

#### Open the app and create two sample files

Follow [Getting started](#getting-started). Use this command in the backend terminal to select the built-in extractor so the demo gives predictable results. If FastAPI is already running, stop it first.

```bash
ANTHROPIC_API_KEY="" python -m uvicorn app.main:app --reload
```

Open [DocIntel](http://localhost:5173). Paste this block into a spare terminal to create an invoice with an incorrect total and an unreadable PDF.

```bash
demo_dir=$(mktemp -d)
demo_id=$(date +%s)
cat > "$demo_dir/invoice-$demo_id.csv" <<EOF
Text
Invoice Number: DEMO-$demo_id
Invoice Date: 2026-01-15
Supplier: Demo Supplies
Customer: Demo Customer
Subtotal: 100.00
Tax: 10.00
Total: 115.00 USD
EOF
printf 'This is an unreadable PDF.\n' > "$demo_dir/broken-$demo_id.pdf"
printf 'Sample folder: %s\nInvoice to search for: invoice-%s.csv\n' "$demo_dir" "$demo_id"
```

#### Check each Task 6 workflow

| Step | What to do | What you should see |
| --- | --- | --- |
| 1. Upload during a search | Search for `no-matching-documents`. With the search still active, open the file picker and choose both files from the sample folder. On macOS, press **Command-Shift-G** in the picker and paste the folder path. | The search clears, both files appear, and the invoice opens. |
| 2. Watch processing | Keep the page open. | The invoice reaches `needs_review` and the PDF reaches `failed`. Small files can finish before you see `queued` or `processing`. |
| 3. Inspect the invoice | Open **Extracted text** and look at the invoice fields and issues. | The text contains **Demo Supplies**, the `total` field shows `115.00`, and the issues include `total_mismatch`. |
| 4. Save a correction | Change `total` to `110.00` and click **Save corrections**. Refresh the browser and reopen the invoice. | The `total_mismatch` issue disappears, and `110.00` survives the refresh. The built-in extractor flags the missing line items for review, so `needs_review` is expected. |
| 5. Find it again | Search for the invoice filename printed in the terminal. Then clear the search box and click **Search**. | The search finds the invoice and hides the PDF. Clearing the search brings both files back. |
| 6. Retry a failed file | Open the PDF, click **Reprocess**, and open **History**. | History includes **Reprocessing requested**. The PDF returns to `failed` because the file is still unreadable. |

For your walkthrough recording, show steps 1–5 in order. Pause on `total_mismatch` before you save, then show the corrected `110.00` after refreshing.

#### Check line-item editing

If you already have an invoice with line items, edit a cell, save, and reopen the invoice after refreshing to verify that your edit persisted.

To use the sample invoice, open [Swagger UI](http://localhost:8000/docs). Run `GET /api/documents/search` with the sample filename as `q` and copy the invoice's `id`. Use it as `doc_id` in `PATCH /api/documents/{doc_id}/result` with this request body.

```json
{
  "line_items": [
    { "description": "Supplies", "quantity": "1", "unit_price": "100.00", "amount": "90.00" }
  ]
}
```

Refresh DocIntel, reopen the invoice, and change **Amount** to `100.00`. Save and refresh again. The new amount persists, and the `line_item_mismatch` issue disappears.

### Run automated checks

Build the frontend from the repository root after installing its dependencies.

```bash
npm --prefix frontend run build
```

Run the backend tests from the activated environment in `backend/`. To include the API integration tests, set `TEST_DATABASE_URL` to a PostgreSQL connection URL first. Each API integration test creates and drops its own schema.

```bash
python -m pytest -q
```

## Configuration

The backend loads settings from `backend/.env` and gives process environment variables precedence. The frontend reads its API URL in [`frontend/src/api.js`](frontend/src/api.js).

| Variable | Default or behavior |
| --- | --- |
| `DATABASE_URL` | Defaults to `postgresql+psycopg2://postgres:postgres@localhost:5432/docintel`. |
| `UPLOAD_DIR` | Defaults to `./uploads`, relative to the backend's working directory. |
| `ANTHROPIC_API_KEY` | Optional. Export it before starting the backend to enable Anthropic extraction. An empty key selects the regex fallback. |
| `LLM_MODEL` | Overrides the Anthropic model used by the backend. |
| `CORS_ORIGINS` | Defaults to `["http://localhost:5173"]`. Use a JSON array when setting it for the backend. |
| `VITE_API_URL` | Defaults to `http://localhost:8000/api/documents`. Include `/api/documents` in the base URL. |

## API reference

Successful responses use the Pydantic schemas declared on each route. See [Swagger UI](http://localhost:8000/docs) for the full request and response shapes.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Check whether the API is responding. |
| `POST /api/documents` | Upload files using the multipart field `files`. A supported, nonempty batch returns HTTP 202 and one summary per document. |
| `GET /api/documents` | List documents. Supports `status`, `limit` from 1 to 200, and nonnegative `offset`. |
| `GET /api/documents/{id}` | Get the status, extracted text, invoice result, validation issues, and events. |
| `GET /api/documents/search` | Search extracted text, filenames, invoice numbers, and supplier or customer names with `q`. Supports `limit` from 1 to 100. |
| `PATCH /api/documents/{id}/result` | Update invoice fields and rerun validation. Returns HTTP 409 while the document is queued or processing. |
| `POST /api/documents/{id}/reprocess` | Queue an existing document again. Returns HTTP 409 if it is already queued or processing. |

## Where to make changes

| Change | Start here |
| --- | --- |
| Add a file format | Add the reader in [`processors/`](backend/app/processors/), then update the [ingestion dispatch](backend/app/services/ingestion_service.py), [upload allowlist](backend/app/core/config.py), and [file picker](frontend/src/App.jsx). |
| Change an invoice field | Check the [extractor](backend/app/services/extraction_service.py), [table model](backend/app/models/entities.py), [repository field list](backend/app/repositories/document_repository.py), [correction field list](backend/app/services/document_service.py), and [API schemas](backend/app/schemas/document.py). Update the [review form](frontend/src/App.jsx) if the field is editable. |
| Change a validation rule | Edit [`validation_service.py`](backend/app/services/validation_service.py) and its [unit tests](backend/tests/test_validation.py). Both processing and manual corrections use the service. |

## Known issues

- **Extraction.** Each file has one invoice result. Large files containing multiple invoices need segmentation. The fallback leaves line items empty and can misread invoice numbers or signed amounts.
- **Pending work.** PDF-to-PDF and PDF-to-Excel reconciliation, semantic search, durable jobs, authentication, rate limiting, migrations, automated OCR coverage, a recorded walkthrough, and an AI-assistance disclosure.
