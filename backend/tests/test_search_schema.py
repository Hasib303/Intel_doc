from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex

from app.models.entities import Document


def test_postgres_document_search_index_can_be_created():
    indexes = {index.name: index for index in Document.__table__.indexes}
    statement = CreateIndex(indexes["ix_documents_text_fts"]).compile(dialect=postgresql.dialect())

    assert "USING gin (to_tsvector('english'::regconfig, extracted_text))" in str(statement)
