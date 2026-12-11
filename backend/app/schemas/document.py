from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LineItem(BaseModel):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None


class InvoiceFields(BaseModel):
    invoice_number: str | None = None
    invoice_date: str | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    currency: str | None = None
    line_items: list[LineItem] = []
    uncertain_fields: list[str] = []

    @field_validator("line_items", "uncertain_fields", mode="before")
    @classmethod
    def normalize_null_lists(cls, value):
        return [] if value is None else value


class ResultOut(InvoiceFields):
    model_config = ConfigDict(from_attributes=True)
    manually_corrected: bool = False


class ResultUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_number: str | None = Field(default=None, max_length=100)
    invoice_date: str | None = Field(default=None, max_length=20)
    supplier_name: str | None = Field(default=None, max_length=255)
    customer_name: str | None = Field(default=None, max_length=255)
    subtotal: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    tax: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    total: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    line_items: list[LineItem] | None = None


class IssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    field: str | None
    severity: str
    message: str


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    stage: str
    message: str
    created_at: datetime


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    filename: str
    file_type: str
    status: str
    error: str | None
    page_count: int
    created_at: datetime
    result: ResultOut | None = None


class DocumentDetail(DocumentSummary):
    extracted_text: str | None = None
    issues: list[IssueOut] = []
    events: list[EventOut] = []
