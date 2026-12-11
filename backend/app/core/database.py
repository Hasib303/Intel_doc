from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import EMBEDDING_DIMENSION, settings

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=10)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def init_db() -> None:
    from app.models.entities import document_search_index

    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('docintel_schema'))"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(conn)
        columns = {column["name"] for column in inspect(conn).get_columns("documents")}
        if "embedding" in columns or "semantic_embedding" not in columns:
            conn.execute(text(
                f"ALTER TABLE documents ADD COLUMN IF NOT EXISTS semantic_embedding vector({EMBEDDING_DIMENSION}), "
                "DROP COLUMN IF EXISTS embedding"
            ))
        document_search_index.create(conn, checkfirst=True)
