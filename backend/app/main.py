from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.container import backfill_document_embeddings
from app.core.database import init_db
from app.handlers import documents


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    backfill_document_embeddings()
    yield


app = FastAPI(title="Document Intelligence API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
app.include_router(documents.router)


@app.get("/health")
def health():
    return {"status": "ok"}
