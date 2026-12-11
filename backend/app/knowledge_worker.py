import logging
import time
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.core.container import build_knowledge_service
from app.core.database import SessionLocal, init_db
from app.services.knowledge_service import BACKEND_ERRORS

log = logging.getLogger(__name__)
RETRY_ERRORS = (*BACKEND_ERRORS, OperationalError)


def run() -> None:
    init_db()
    if not settings.knowledge_enabled:
        raise RuntimeError("Set LLAMA_SERVER_URL and QDRANT_URL to run the knowledge indexer")
    with httpx.Client(timeout=httpx.Timeout(60, connect=3)) as client:
        recheck_at = 0.0
        while True:
            try:
                if time.monotonic() >= recheck_at:
                    with SessionLocal.begin() as db:
                        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('docintel_knowledge'))"))
                        service = build_knowledge_service(db, client)
                        if service.vectors.ensure_collection():
                            service.repository.reset()
                    recheck_at = time.monotonic() + 30

                with SessionLocal.begin() as db:
                    service = build_knowledge_service(db, client)
                    doc = service.repository.next_document()
                    if doc:
                        try:
                            service.index(doc)
                        except BACKEND_ERRORS as exc:
                            log.warning("Indexing document %s failed (%s)", doc.id, type(exc).__name__)
                            retry_at = datetime.now(timezone.utc) + timedelta(seconds=15)
                            service.repository.set_state(doc.id, retry_at=retry_at)
                if doc is None:
                    time.sleep(2)
            except RETRY_ERRORS as exc:
                recheck_at = 0.0
                log.warning("Knowledge index setup or database unavailable (%s)", type(exc).__name__)
                time.sleep(5)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    run()
