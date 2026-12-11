import asyncio
import json
import logging

from arq.connections import ArqRedis, RedisSettings
from redis.asyncio import ConnectionPool
from redis.asyncio.retry import Retry
from redis.backoff import ExponentialBackoff
from redis.exceptions import ConnectionError, RedisError, TimeoutError

from app.core.config import settings

log = logging.getLogger(__name__)

DOCUMENT_QUEUE = "docintel:queue:documents"
KNOWLEDGE_QUEUE = "docintel:queue:knowledge"
PROCESS_DOCUMENT = "process_document"
INDEX_DOCUMENT = "index_document"
RECOVERY_BATCH = 100


def serialize_job(data: dict) -> bytes:
    return json.dumps(data).encode()


class JobQueue:
    def __init__(self, redis: ArqRedis):
        self.redis = redis

    async def process(self, *document_ids: str) -> None:
        await self._enqueue(PROCESS_DOCUMENT, DOCUMENT_QUEUE, document_ids)

    async def index(self, *document_ids: str) -> None:
        if settings.knowledge_enabled:
            await self._enqueue(INDEX_DOCUMENT, KNOWLEDGE_QUEUE, document_ids)

    async def _enqueue(self, function: str, queue: str, document_ids: tuple[str, ...]) -> None:
        try:
            for doc_id in document_ids:
                await self.redis.enqueue_job(function, doc_id, _queue_name=queue, _job_id=f"docintel:{function}:{doc_id}")
        except RedisError as error:
            log.warning("Could not enqueue %s. Pending documents will be recovered (%s)", function, type(error).__name__)


def api_redis() -> ArqRedis:
    pool = ConnectionPool.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1)
    return ArqRedis(pool_or_conn=pool, job_serializer=serialize_job, job_deserializer=json.loads)


async def initialize_worker(_: dict) -> None:
    from app.core.database import init_db

    await asyncio.to_thread(init_db)


def worker_redis_settings() -> RedisSettings:
    config = RedisSettings.from_dsn(settings.redis_url)
    config.retry_on_error = [ConnectionError, TimeoutError]
    config.retry = Retry(ExponentialBackoff(cap=2), retries=20)
    return config
