import asyncio
import json

from arq import cron
from arq.worker import func

from app.core import database
from app.core.container import build_processing_service
from app.repositories.document_repository import DocumentRepository, processing_lock
from app.workers.queue.queue import (
    DOCUMENT_QUEUE,
    PROCESS_DOCUMENT,
    RECOVERY_BATCH,
    JobQueue,
    initialize_worker,
    serialize_job,
    worker_redis_settings,
)


def _process_document(doc_id: str) -> None:
    with processing_lock(database.engine, doc_id) as connection:
        if connection is not None:
            with database.SessionLocal(bind=connection) as db:
                build_processing_service(db).process(doc_id)


async def process_document(ctx: dict, doc_id: str) -> None:
    await asyncio.to_thread(_process_document, doc_id)
    await JobQueue(ctx["redis"]).index(doc_id)


def _pending_documents() -> list[str]:
    with database.SessionLocal() as db:
        return DocumentRepository(db).pending_processing_ids(RECOVERY_BATCH)


async def recover_document_jobs(ctx: dict) -> None:
    await JobQueue(ctx["redis"]).process(*(await asyncio.to_thread(_pending_documents)))


class WorkerSettings:
    functions = [func(process_document, name=PROCESS_DOCUMENT)]
    queue_name = DOCUMENT_QUEUE
    cron_jobs = [cron(recover_document_jobs, second=set(range(0, 60, 5)), run_at_startup=True)]
    redis_settings = worker_redis_settings()
    job_serializer = serialize_job
    job_deserializer = json.loads
    on_startup = initialize_worker
    job_completion_wait = 15
    job_timeout = 900
    max_jobs = 1
    keep_result = 0
