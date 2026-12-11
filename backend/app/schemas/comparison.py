from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.schemas.document import LineItem

DocumentId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=36)]


class CompareDocumentsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_ids: list[DocumentId] = Field(min_length=2, max_length=100)

    @field_validator("document_ids")
    @classmethod
    def require_distinct_ids(cls, ids: list[str]) -> list[str]:
        if len(ids) != len(set(ids)):
            raise ValueError("Document IDs must be distinct")
        return ids


class InvoiceRecord(BaseModel):
    location: str = Field(min_length=1)
    invoice_number: str | None
    invoice_date: str | None
    supplier_name: str | None
    customer_name: str | None
    subtotal: Decimal | None
    tax: Decimal | None
    total: Decimal | None
    currency: str | None
    line_items: list[LineItem] | None


class DocumentInvoices(BaseModel):
    document_id: str
    invoices: list[InvoiceRecord]


class InvoiceExtraction(BaseModel):
    documents: list[DocumentInvoices]


class ComparedDocument(BaseModel):
    document_id: str
    filename: str


class ComparedInvoice(InvoiceRecord):
    document_id: str


class InvoiceGroup(BaseModel):
    invoice_number: str
    records: list[ComparedInvoice]


class InvoiceDifference(InvoiceGroup):
    differing_fields: list[str]


class MissingInvoice(InvoiceGroup):
    missing_document_ids: list[str]


class ComparisonFindings(BaseModel):
    documents: list[ComparedDocument]
    matches: list[InvoiceGroup] = Field(default_factory=list)
    differences: list[InvoiceDifference] = Field(default_factory=list)
    missing_records: list[MissingInvoice] = Field(default_factory=list)
    ambiguous_records: list[InvoiceGroup] = Field(default_factory=list)
    unkeyed_records: list[ComparedInvoice] = Field(default_factory=list)


class CompareDocumentsResponse(ComparisonFindings):
    report_markdown: str
