"""Handler layer: HTTP concerns only; delegates to services."""
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile
from pydantic import StringConstraints

from app.core.container import get_document_service, run_processing_job
from app.schemas.document import DocumentDetail, DocumentSummary, ResultUpdate
from app.services.document_service import DocumentError, DocumentService

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _http(e: DocumentError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


@router.post("", response_model=list[DocumentSummary], status_code=202)
async def upload(files: list[UploadFile], bg: BackgroundTasks, svc: DocumentService = Depends(get_document_service)):
    docs = []
    for f in files:
        try:
            doc = svc.register_upload(f.filename or "unnamed", await f.read())
        except DocumentError as e:
            raise _http(e)
        bg.add_task(run_processing_job, doc.id)
        docs.append(doc)
    return docs


@router.get("", response_model=list[DocumentSummary])
def list_documents(status: Literal["queued", "processing", "completed", "needs_review", "failed"] | None = None,
                   limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                   svc: DocumentService = Depends(get_document_service)):
    return svc.list(status, limit, offset)


@router.get("/search", response_model=list[DocumentSummary])
def search(q: Annotated[str, Query(min_length=1), StringConstraints(strip_whitespace=True)],
           limit: int = Query(20, ge=1, le=100),
           svc: DocumentService = Depends(get_document_service)):
    return svc.search(q, limit)


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: str, svc: DocumentService = Depends(get_document_service)):
    try:
        return svc.get(doc_id)
    except DocumentError as e:
        raise _http(e)


@router.patch("/{doc_id}/result", response_model=DocumentDetail)
def correct_result(doc_id: str, body: ResultUpdate, svc: DocumentService = Depends(get_document_service)):
    try:
        return svc.correct(doc_id, body.model_dump(exclude_unset=True, mode="json"))
    except DocumentError as e:
        raise _http(e)


@router.post("/{doc_id}/reprocess", response_model=DocumentSummary, status_code=202)
def reprocess(doc_id: str, bg: BackgroundTasks, svc: DocumentService = Depends(get_document_service)):
    try:
        doc = svc.prepare_reprocess(doc_id)
    except DocumentError as e:
        raise _http(e)
    bg.add_task(run_processing_job, doc.id)
    return doc
