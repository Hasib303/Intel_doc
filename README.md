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
- [Test the running stack](#test-the-running-stack)
- [Where to make changes](#where-to-make-changes)
- [Known issues](#known-issues)

## Stack

| Concern | Choice |
| --- | --- |
| Frontend | React 18 and Vite |
| Backend | Python 3.12, FastAPI, and Uvicorn |
| Data access | SQLAlchemy 2.0 with psycopg2 and PostgreSQL 16 |
| Background jobs | ARQ workers with local Redis |
| API schemas | Pydantic v2 |
| File readers | PyMuPDF for PDFs, Tesseract and Pillow for OCR, pandas with openpyxl and xlrd for spreadsheets |
| Invoice extraction | Gemini when configured, with a regex fallback |
| Search | PostgreSQL keyword search, llama-server embeddings, and Qdrant vector search |

## Architecture

### Layers

```text
Vite → FastAPI
       ├── PostgreSQL
       ├── llama-server
       ├── Qdrant
       └── Redis
           ├── Document worker
           │   ├── PostgreSQL
           │   └── Redis (queues indexing)
           └── Knowledge worker
               ├── PostgreSQL
               ├── llama-server
               └── Qdrant
```

Both services use the same repository. `DocumentService` writes original files to the upload directory, and `ProcessingService` reads them through `IngestionService`.

| Layer | What belongs there |
| --- | --- |
| [Handlers](backend/app/handlers/documents.py) | Routes under `/api/documents`, request inputs, HTTP responses, and Redis job submissions. Handlers translate `DocumentError` into FastAPI errors with a `detail` field. |
| [Services](backend/app/services/) | `DocumentService` handles operations requested by users. `ProcessingService` coordinates the background job. Separate services handle file ingestion, invoice extraction, and validation rules. |
| [Workers](backend/app/workers/) | Separate ARQ workers consume document and knowledge jobs. A job carries the document ID. |
| [Processors](backend/app/processors/) | Format-specific readers. They return text and a page or sheet count to `IngestionService`. The PDF reader uses OCR when a page has too little digital text. |
| [Repository](backend/app/repositories/document_repository.py) | Queries and writes for documents, results, issues, and history. It also implements duplicate lookup and keyword search. Each upload batch, correction, and requeue is saved in one transaction. |
| [API schemas](backend/app/schemas/document.py) | Pydantic models define the HTTP payloads. `ResultUpdate` validates corrections. `DocumentSummary` and `DocumentDetail` define responses. |
| [Database models](backend/app/models/entities.py) | SQLAlchemy models map documents, invoice results, validation issues, and processing events to PostgreSQL tables. |

### Request lifecycle

1. `App.jsx` passes the selected files to `api.upload()`. The API client posts multipart form data to `POST /api/documents`.
2. The upload handler calls `DocumentService.register_uploads()`. The service validates the batch before saving the files and creating the `queued` records. After PostgreSQL commits, the handler queues a job in Redis for each accepted document and returns HTTP 202.
3. The document worker calls `ProcessingService`. It marks the document `processing`, stores its text, and extracts invoice fields. It checks for duplicates, runs validation, and saves the result, issues, and processing events.
4. The document worker queues the result for indexing. The frontend polls the API while the document is queued or processing. The detail view shows the final status, invoice fields, issues, and history. Saving corrections calls the API to update the result and rerun validation.

The final status is `completed` when validation finds no issues, `needs_review` when it finds issues, or `failed` when processing raises an error.

### Knowledge base

PostgreSQL stores the extracted text and invoice fields. The indexer reads finished documents, including earlier uploads, and sends overlapping text chunks and invoice metadata to llama-server. It stores the 768-dimensional embeddings in Qdrant. The model is [Unsloth EmbeddingGemma 2 UD-Q4_K_XL](https://huggingface.co/unsloth/embeddinggemma-2-GGUF/blob/main/embeddinggemma-2-UD-Q4_K_XL.gguf).

Search returns keyword matches first, followed by semantic matches ranked by the best chunk per document. PostgreSQL checks each indexed revision before serving results. Corrections and reprocessing invalidate the previous revision and queue the updated document for indexing. Search falls back to keyword matches while llama-server or Qdrant is unavailable. The indexer retries failed writes.

### Dependency injection

[FastAPI's `Depends` providers](backend/app/core/container.py) open a database session for the request, pass it to `DocumentRepository`, and inject `DocumentService` into the handler. The session closes when the request dependency finishes.

Each job opens its own database session. The workers also look for pending PostgreSQL records so they can recover uploads accepted during a Redis outage, resume interrupted document processing, and index older documents. PostgreSQL locks prevent concurrent processing of the same document. [Alembic migrations](backend/app/migrations/) manage the PostgreSQL schema.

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
├── docker-compose.yml                # Local PostgreSQL and self-hosted Qdrant
├── backend/
│   ├── app/
│   │   ├── main.py                   # FastAPI entry point
│   │   ├── workers/                 # Document and knowledge ARQ workers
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
│   │   ├── repositories/             # PostgreSQL and Qdrant access
│   │   ├── migrations/               # Alembic configuration and schema revisions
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

Run PostgreSQL and Qdrant in Docker Compose. Run Redis, llama-server, FastAPI, both ARQ workers, and Vite on the host.

### Start PostgreSQL and Qdrant

Start PostgreSQL and Qdrant from the repository root.

```bash
docker compose up -d --wait db qdrant
```

PostgreSQL listens on `127.0.0.1:5432` and creates the `docintel` database on first start. Qdrant listens on `127.0.0.1:6333`. Compose persists data in the `pgdata` and `qdrant-data` volumes. If a port is already in use, set `POSTGRES_PORT` or `QDRANT_PORT` before starting Compose and use that port in the backend connection URL.

### Start Redis

Install Redis on the host. From the repository root, start it on loopback with append-only persistence.

```bash
mkdir -p .redis
redis-server --bind 127.0.0.1 --port 6379 --dir "$PWD/.redis" --appendonly yes
```

### Start llama-server

Install a native [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases) that supports EmbeddingGemma 2. On first launch, the command downloads the exact text model from Hugging Face into the llama.cpp cache.

```bash
llama-server --hf-repo unsloth/embeddinggemma-2-GGUF --hf-file embeddinggemma-2-UD-Q4_K_XL.gguf --no-mmproj --alias embeddinggemma-2-UD-Q4_K_XL --embeddings --ctx-size 4096 --batch-size 4096 --ubatch-size 4096 --parallel 1 --host 127.0.0.1 --port 8080
curl -fsS http://127.0.0.1:8080/health
```

Run the health check in a separate terminal. If you already downloaded the GGUF, replace the `--hf-repo` and `--hf-file` options with `--model /path/to/embeddinggemma-2-UD-Q4_K_XL.gguf`.

### Start the API, workers, and frontend

Install Python 3.12 and Tesseract on the host. Set the following in `backend/.env` for the default Compose ports.

```dotenv
DATABASE_URL=postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/docintel
REDIS_URL=redis://127.0.0.1:6379/0
LLAMA_SERVER_URL=http://127.0.0.1:8080
QDRANT_URL=http://127.0.0.1:6333
GEMINI_API_KEY=
```

From `backend/`, install the dependencies and start FastAPI.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alembic -c app/migrations/alembic.ini upgrade head
python -m uvicorn app.main:app --reload
```

Run the migration before starting the API or workers. For an existing database created by the app before Alembic, verify that the four document tables, constraints, and indexes match [the initial revision](backend/app/migrations/versions/0001_initial_schema.py). If `knowledge_index` already exists, verify it against [the knowledge-index revision](backend/app/migrations/versions/0002_knowledge_index.py). Then run `python -m alembic -c app/migrations/alembic.ini stamp 0001_initial_schema` from `backend/` and run `upgrade head` as above. The upgrade preserves an existing `knowledge_index` table and its rows.

From `backend/`, activate the same virtual environment in two more terminals. Run one worker command per terminal.

```bash
python -m arq app.workers.document_worker.WorkerSettings
python -m arq app.workers.knowledge_worker.WorkerSettings
```

The document worker handles uploads and reprocessing. The knowledge worker updates Qdrant. A processed file can appear in keyword search while it waits for semantic indexing.

With Node.js installed, run `npm ci` and `npm run dev` from `frontend/` in another terminal. Open [DocIntel](http://localhost:5173) or [Swagger UI](http://localhost:8000/docs).

## Testing

### Verify the frontend in your browser

#### Open the app and create two sample files

Follow [Getting started](#getting-started). Use this command for the document worker to select the built-in extractor for predictable results. If the document worker is already running, stop it first.

```bash
GEMINI_API_KEY="" python -m arq app.workers.document_worker.WorkerSettings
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
| 5. Find it again | Search for the invoice filename printed in the terminal. Then click **Clear**. | The search finds the invoice and hides the PDF. Clearing the search brings both files back. |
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

Run the backend tests from the activated environment in `backend/`. To include the API integration tests, set `TEST_DATABASE_URL` to a PostgreSQL connection URL first. Each API integration test applies the migrations in its own schema and drops the schema afterward.

```bash
python -m pytest -q
```

## Configuration

The backend loads settings from `backend/.env` and gives process environment variables precedence. The frontend reads its API URL in [`frontend/src/api.js`](frontend/src/api.js).

| Variable | Default or behavior |
| --- | --- |
| `DATABASE_URL` | Defaults to `postgresql+psycopg2://postgres:postgres@localhost:5432/docintel`. |
| `REDIS_URL` | Defaults to `redis://127.0.0.1:6379/0`. Use the same URL for FastAPI and both workers. |
| `UPLOAD_DIR` | Defaults to `./uploads`, relative to the backend's working directory. |
| `GEMINI_API_KEY` | Set in the backend environment or `backend/.env` to enable Gemini in the API and document worker. Single-document extraction falls back to regex if the key is missing or Gemini fails. |
| `GEMINI_MODEL` | Defaults to `gemini-3.8-flash`. Both extraction and comparison use this model. Choose a model that supports structured output. |
| `CORS_ORIGINS` | Defaults to `["http://localhost:5173"]`. Use a JSON array when setting it for the backend. |
| `LLAMA_SERVER_URL` | Base URL for llama-server. Set both this and `QDRANT_URL` to enable semantic search. |
| `QDRANT_URL` | Base URL for Qdrant. Use the same URL and collection in the API and the indexer. |
| `QDRANT_COLLECTION` | Defaults to `docintel_embeddinggemma_2_q4_k_xl_v1`. Use a dedicated collection for each DocIntel database. |
| `SEMANTIC_SCORE_THRESHOLD` | Minimum cosine similarity for semantic matches. Defaults to `0.6`. |
| `VITE_API_URL` | Defaults to `http://localhost:8000/api/documents`. Include `/api/documents` when setting a different URL. |

## API reference

Successful responses use the Pydantic schemas declared on each route. See [Swagger UI](http://localhost:8000/docs) for the full request and response shapes.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Check whether the API is responding. |
| `POST /api/documents` | Upload files using the multipart field `files`. A supported, nonempty batch returns HTTP 202 and one summary per document. |
| `GET /api/documents` | List documents. Supports `status`, `limit` from 1 to 200, and nonnegative `offset`. |
| `POST /api/documents/compare` | Compare invoice records across processed documents and return structured findings and a Markdown report. |
| `GET /api/documents/{id}` | Get the status, extracted text, invoice result, validation issues, and events. |
| `GET /api/documents/search` | Search documents by keyword, with exact filename and invoice number matches first. When enabled, semantic search fills remaining slots. Supply `q` up to 2,048 characters and `limit` from 1 to 100. |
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
| `records`, `notes` | Rows and review notes for the comparison UI. Each row supplies field values by document, source locations, and a display status. |
| `matches` | Invoice numbers found exactly once in each selected document with matching values. |
| `differences` | Invoice numbers found in multiple documents with differing fields. Each item lists `differing_fields` and includes the records with the field values. Amounts are decimal strings. |
| `missing_records` | Invoice numbers absent from one or more selected documents, with `missing_document_ids`. A record can also have differences among the files that contain it. |
| `ambiguous_records` | Invoice numbers that occur more than once in a document. Each item includes the duplicate records for review. |
| `unkeyed_records` | Records without a readable invoice number. |
| `report_markdown` | Reviewer-facing summary of the findings. |

Each invoice record includes its document ID and source location. The endpoint returns `404` for unknown IDs, `409` for documents that cannot yet be compared, and `413` when the serialized document input exceeds 500,000 bytes. Missing Gemini configuration returns `503`. A failed or invalid Gemini response returns `502`, and a timeout returns `504`.

## Test the running stack

Start the test databases in a separate Compose project from the repository root.

```bash
POSTGRES_PORT=55433 QDRANT_PORT=56333 docker compose -p docintel-kb-workflow up -d --wait db qdrant
```

Start the API and Vite as above, with the API set to `DATABASE_URL=postgresql+psycopg2://postgres:postgres@127.0.0.1:55433/docintel`, `QDRANT_URL=http://127.0.0.1:56333`, `LLAMA_SERVER_URL=http://127.0.0.1:8080`, and `REDIS_URL=redis://127.0.0.1:6380/0`. The test starts its own Redis, llama-server, and ARQ workers. Keep the test ports free and use a local copy of the GGUF.

```bash
cd backend
source .venv/bin/activate
DATABASE_URL=postgresql+psycopg2://postgres:postgres@127.0.0.1:55433/docintel python -m tests.workflow_knowledge --project docintel-kb-workflow --qdrant http://127.0.0.1:56333 --model /path/to/embeddinggemma-2-UD-Q4_K_XL.gguf
cd ..
POSTGRES_PORT=55433 QDRANT_PORT=56333 docker compose -p docintel-kb-workflow down
```

The test checks job persistence across a Redis restart, recovery of interrupted processing, and search after llama-server and Qdrant restarts. Use `--llama-server` or `--redis-server` for executables outside `PATH`. Use `--api`, `--web`, `--redis-port`, or `--llama-port` for different local ports.

## Where to make changes

| Change | Start here |
| --- | --- |
| Add a file format | Add the reader in [`processors/`](backend/app/processors/), then update the [ingestion dispatch](backend/app/services/ingestion_service.py), [upload allowlist](backend/app/core/config.py), and [file picker](frontend/src/App.jsx). |
| Change an invoice field | Check the [extractor](backend/app/services/extraction_service.py), [table model](backend/app/models/entities.py), [repository field list](backend/app/repositories/document_repository.py), [correction field list](backend/app/services/document_service.py), and [API schemas](backend/app/schemas/document.py). Update the [review form](frontend/src/App.jsx) if the field is editable. |
| Change a validation rule | Edit [`validation_service.py`](backend/app/services/validation_service.py) and its [unit tests](backend/tests/test_validation.py). Both processing and manual corrections use the service. |

## Known issues

- **Extraction.** Each file has one invoice result. Large files containing multiple invoices need segmentation. The fallback leaves line items empty and can misread invoice numbers or signed amounts.
- **Comparison.** The UI selects documents and displays comparison results when the comparison API is available. PDF-to-PDF and PDF-to-Excel reconciliation still need that endpoint.
- **Pending work.** Authentication, rate limiting, automated OCR coverage, a recorded walkthrough, and an AI-assistance disclosure.
