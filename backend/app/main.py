from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import init_db
from app.handlers import documents
from app.workers.queue.queue import JobQueue, api_redis


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    redis = api_redis()
    app.state.job_queue = JobQueue(redis)
    try:
        yield
    finally:
        await redis.aclose(close_connection_pool=True)


app = FastAPI(title="Document Intelligence API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
app.include_router(documents.router)


@app.get("/health")
def health():
    return {"status": "ok"}
