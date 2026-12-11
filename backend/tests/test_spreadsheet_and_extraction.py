import pandas as pd
import pytest
from pydantic import SecretStr

from app.llm_models.gemini import GeminiClient
from app.processors.errors import ProcessingError
from app.processors.spreadsheet_processor import extract_spreadsheet
from app.services.extraction_service import ExtractionService, to_number
from app.services.ingestion_service import IngestionService


def test_multi_sheet_xlsx(tmp_path):
    p = tmp_path / "a.xlsx"
    with pd.ExcelWriter(p) as w:
        pd.DataFrame({"item": ["x"], "amount": [5]}).to_excel(w, sheet_name="S1", index=False)
        pd.DataFrame({"item": ["y"], "amount": [7]}).to_excel(w, sheet_name="S2", index=False)
    text, n = extract_spreadsheet(str(p))
    assert n == 2 and "S1" in text and "S2" in text


def test_csv(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("item,amount\nx,5\n")
    assert "x,5" in extract_spreadsheet(str(p))[0]


def test_corrupted_file_raises(tmp_path):
    p = tmp_path / "bad.xlsx"
    p.write_bytes(b"not a real xlsx")
    with pytest.raises(ProcessingError):
        IngestionService().extract(str(p), "xlsx")


def test_corrupted_pdf_raises(tmp_path):
    p = tmp_path / "bad.pdf"
    p.write_bytes(b"garbage")
    with pytest.raises(ProcessingError):
        IngestionService().extract(str(p), "pdf")


@pytest.fixture
def unconfigured_extractor():
    return ExtractionService(GeminiClient(SecretStr(""), "unused"))


def test_heuristic_does_not_invent(unconfigured_extractor):
    d = unconfigured_extractor.extract("hello world")
    assert d["invoice_number"] is None and d["total"] is None and "total" in d["uncertain_fields"]


def test_heuristic_totals(unconfigured_extractor):
    d = unconfigured_extractor.extract("Invoice No: INV-77\nSubtotal: $100.00\nTax: $10.00\nTotal: $110.00")
    assert d["invoice_number"] == "INV-77" and d["subtotal"] == 100 and d["total"] == 110


def test_to_number():
    assert to_number("1,234.50") == 1234.5 and to_number("12,50") == 12.5 and to_number("abc") is None
