from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.handlers import documents


app = FastAPI(title="Document Intelligence API")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
app.include_router(documents.router)


@app.get("/health")
def health():
    return {"status": "ok"}
