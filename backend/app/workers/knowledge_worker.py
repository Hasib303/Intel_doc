import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

import httpx
from arq import cron
from arq.worker import func
from sqlalchemy import text

from app.core import database
from app.core.config import settings
from app.core.container import build_knowledge_service
from app.services.knowledge_service import BACKEND_ERRORS
from app.workers.queue.queue import (
    INDEX_DOCUMENT,
    KNOWLEDGE_QUEUE,
    RECOVERY_BATCH,
    JobQueue,
    initialize_worker,
    serialize_job,
    worker_redis_settings,
)

log = logging.getLogger(__name__)


def _index_document(doc_id: str) -> None:
    with httpx.Client(timeout=httpx.Timeout(60, connect=3)) as client, database.SessionLocal.begin() as db:
        service = build_knowledge_service(db, client)
        doc = service.repository.pending_document(doc_id)
        if doc is None:
            return
        try:
            service.index(doc)
        except BACKEND_ERRORS as error:
            log.warning("Indexing document %s failed (%s)", doc.id, type(error).__name__)
            retry_at = datetime.now(timezone.utc) + timedelta(seconds=15)
            service.repository.set_state(doc.id, retry_at=retry_at)


async def index_document(_: dict, doc_id: str) -> None:
    if settings.knowledge_enabled:
        await asyncio.to_thread(_index_document, doc_id)


def _pending_documents() -> list[str]:
    with httpx.Client(timeout=5) as client, database.SessionLocal.begin() as db:
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('docintel_knowledge'))"))
        service = build_knowledge_service(db, client)
        if service.vectors.ensure_collection():
            service.repository.reset()
        return service.repository.pending_document_ids(RECOVERY_BATCH)


async def recover_knowledge_jobs(ctx: dict) -> None:
    if not settings.knowledge_enabled:
        return
    try:
        doc_ids = await asyncio.to_thread(_pending_documents)
    except BACKEND_ERRORS as error:
        log.warning("Cannot check pending knowledge jobs (%s)", type(error).__name__)
        return
    await JobQueue(ctx["redis"]).index(*doc_ids)


class WorkerSettings:
    functions = [func(index_document, name=INDEX_DOCUMENT)]
    queue_name = KNOWLEDGE_QUEUE
    cron_jobs = [cron(recover_knowledge_jobs, second=set(range(0, 60, 10)), run_at_startup=True)]
    redis_settings = worker_redis_settings()
    job_serializer = serialize_job
    job_deserializer = json.loads
    on_startup = initialize_worker
    job_completion_wait = 15
    job_timeout = 900
    max_jobs = 2
    keep_result = 0
