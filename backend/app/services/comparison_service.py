import json
from collections import Counter, defaultdict
from typing import Literal

from pydantic import ValidationError

from app.llm_models.gemini import GeminiClient, GeminiError, GeminiTimeout, GeminiUnavailable
from app.prompts.document_comparison import EXTRACT_INVOICES, WRITE_REPORT
from app.repositories.document_repository import DocumentRepository
from app.schemas.comparison import (
    ComparedDocument,
    ComparedInvoice,
    CompareDocumentsResponse,
    ComparisonField,
    ComparisonFindings,
    ComparisonRecord,
    ComparisonSource,
    InvoiceDifference,
    InvoiceExtraction,
    InvoiceGroup,
    MissingInvoice,
)
from app.services.document_service import DocumentError

MAX_COMPARISON_BYTES = 500_000
COMPARED_FIELDS = ("invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency", "line_items")


class ComparisonService:
    def __init__(self, repo: DocumentRepository, gemini: GeminiClient):
        self.repo = repo
        self.gemini = gemini

    def compare(self, document_ids: list[str]) -> CompareDocumentsResponse:
        documents, sources = self._load_sources(document_ids)
        if len(sources.encode("utf-8")) > MAX_COMPARISON_BYTES:
            raise DocumentError("Selected documents contain too much text for one comparison", 413)

        try:
            extracted = InvoiceExtraction.model_validate_json(
                self.gemini.generate(EXTRACT_INVOICES, sources, schema=InvoiceExtraction)
            )
            if sorted(entry.document_id for entry in extracted.documents) != sorted(document_ids):
                raise GeminiError("Gemini returned inconsistent document IDs")
            findings = _reconcile(documents, extracted)
            report = self.gemini.generate(WRITE_REPORT, findings.model_dump_json())
        except GeminiUnavailable as exc:
            raise DocumentError(str(exc), 503) from None
        except GeminiTimeout as exc:
            raise DocumentError(str(exc), 504) from None
        except GeminiError as exc:
            raise DocumentError(str(exc), 502) from None
        except ValidationError:
            raise DocumentError("Gemini returned invalid invoice data", 502) from None

        records, notes = _review_rows(findings)
        return CompareDocumentsResponse(
            records=records, notes=notes, report_markdown=report, **findings.model_dump()
        )

    def _load_sources(self, document_ids: list[str]) -> tuple[list[ComparedDocument], str]:
        sources = []
        documents = []
        with self.repo.transaction():
            by_id = {doc.id: doc for doc in self.repo.get_for_comparison(document_ids)}
            missing = [doc_id for doc_id in document_ids if doc_id not in by_id]
            if missing:
                raise DocumentError(f"Documents not found: {', '.join(missing)}", 404)

            for doc_id in document_ids:
                doc = by_id[doc_id]
                if doc.status not in ("completed", "needs_review") or not doc.extracted_text:
                    raise DocumentError(f"Document is not ready for comparison: {doc_id}", 409)
                documents.append(ComparedDocument(document_id=doc.id, filename=doc.filename))
                sources.append({
                    "document_id": doc.id,
                    "filename": doc.filename,
                    "file_type": doc.file_type,
                    "text": doc.extracted_text,
                })

        return documents, json.dumps({"documents": sources}, ensure_ascii=False)


def _reconcile(documents: list[ComparedDocument], extracted: InvoiceExtraction) -> ComparisonFindings:
    findings = ComparisonFindings(documents=documents)
    by_document = {entry.document_id: entry.invoices for entry in extracted.documents}
    groups: dict[str, list[ComparedInvoice]] = defaultdict(list)
    for doc in documents:
        for invoice in by_document[doc.document_id]:
            record = ComparedInvoice(document_id=doc.document_id, **invoice.model_dump())
            key = (invoice.invoice_number or "").strip().casefold()
            if not key:
                findings.unkeyed_records.append(record)
            else:
                groups[key].append(record)

    for records in groups.values():
        invoice_number = (records[0].invoice_number or "").strip()
        group = {"invoice_number": invoice_number, "records": records}
        present = {record.document_id for record in records}
        missing = [doc.document_id for doc in documents if doc.document_id not in present]
        if missing:
            findings.missing_records.append(MissingInvoice(missing_document_ids=missing, **group))
        if len(present) < len(records):
            findings.ambiguous_records.append(InvoiceGroup(**group))
            continue
        if len(records) < 2:
            continue
        differences = _differing_fields(records)
        if differences:
            findings.differences.append(InvoiceDifference(differing_fields=differences, **group))
        elif not missing:
            findings.matches.append(InvoiceGroup(**group))
    return findings


def _normalize_text(value: str | None) -> str | None:
    return " ".join((value or "").casefold().split()) or None


def _field_value(record: ComparedInvoice, field: str):
    if field == "line_items":
        return _line_items(record)
    value = getattr(record, field)
    return _normalize_text(value) if isinstance(value, str) else value


def _differing_fields(records: list[ComparedInvoice]) -> list[str]:
    first, *others = records
    return [
        field for field in COMPARED_FIELDS
        if any(_field_value(record, field) != _field_value(first, field) for record in others)
    ]


def _review_rows(findings: ComparisonFindings) -> tuple[list[ComparisonRecord], list[str]]:
    groups = {
        group.invoice_number: group
        for group in (*findings.matches, *findings.differences, *findings.missing_records, *findings.ambiguous_records)
    }
    notes = []
    rows = []
    document_ids = [doc.document_id for doc in findings.documents]
    for group in groups.values():
        counts = Counter(record.document_id for record in group.records)
        missing = [doc_id for doc_id in document_ids if doc_id not in counts]
        if any(count > 1 for count in counts.values()):
            notes.append(f"Invoice {group.invoice_number} appears more than once in a document. Review its source records.")
        rows.append(_review_row(group.invoice_number, group.records, missing))
    rows.extend(_review_row(None, [record], []) for record in findings.unkeyed_records)
    return rows, notes


def _review_row(
    invoice_number: str | None,
    records: list[ComparedInvoice],
    missing: list[str],
) -> ComparisonRecord:
    by_document: dict[str, list[ComparedInvoice]] = defaultdict(list)
    for record in records:
        by_document[record.document_id].append(record)
    unique = [group[0] for group in by_document.values() if len(group) == 1]
    fields = []
    for field in COMPARED_FIELDS:
        normalized = [_field_value(record, field) for record in unique]
        if all(value is None for value in normalized):
            continue
        present = [value for value in normalized if value is not None]
        values = {record.document_id: _display_value(record, field) for record in unique}
        fields.append(ComparisonField(
            field=field,
            values=values,
            differs=any(value != present[0] for value in present[1:]),
            incomplete=len(present) < len(unique),
        ))

    status: Literal["match", "different", "missing", "incomplete", "unidentified"]
    if invoice_number is None:
        status = "unidentified"
    elif len(unique) != len(records):
        status = "incomplete"
    elif missing:
        status = "missing"
    elif any(field.differs for field in fields):
        status = "different"
    elif any(field.incomplete for field in fields):
        status = "incomplete"
    else:
        status = "match"
    return ComparisonRecord(
        invoice_number=invoice_number,
        status=status,
        fields=fields,
        sources=[
            ComparisonSource(document_id=doc_id, location="; ".join(record.location for record in group))
            for doc_id, group in by_document.items()
        ],
        missing_document_ids=missing,
    )


def _display_value(record: ComparedInvoice, field: str) -> str | None:
    value = getattr(record, field)
    if value is None:
        return None
    if field == "line_items":
        return json.dumps(record.model_dump(mode="json")[field], ensure_ascii=False)
    return str(value)


def _line_items(record: ComparedInvoice) -> Counter | None:
    if record.line_items is None:
        return None
    return Counter(
        (_normalize_text(item.description), item.quantity, item.unit_price, item.amount)
        for item in record.line_items
    )
