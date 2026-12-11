from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field, field_validator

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

    @computed_field
    @property
    def id(self) -> str:
        return self.document_id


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


class ComparisonSource(BaseModel):
    document_id: str
    location: str


class ComparisonField(BaseModel):
    field: str
    values: dict[str, str | None]
    differs: bool
    incomplete: bool


class ComparisonRecord(BaseModel):
    invoice_number: str | None
    status: Literal["match", "different", "missing", "incomplete", "unidentified"]
    sources: list[ComparisonSource]
    missing_document_ids: list[str]
    fields: list[ComparisonField]


class CompareDocumentsResponse(ComparisonFindings):
    notes: list[str]
    records: list[ComparisonRecord]
    report_markdown: str
