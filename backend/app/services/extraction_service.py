import logging
import re

from pydantic import ValidationError

from app.llm_models.gemini import GeminiClient, GeminiError, GeminiUnavailable
from app.prompts.invoice_extraction import EXTRACT_INVOICE
from app.schemas.document import InvoiceFields

log = logging.getLogger(__name__)

_NUM = r"([\d.,]+)"


def to_number(s):
    if s is None:
        return None
    s = str(s).strip().replace(" ", "")
    if s.count(",") and s.count("."):
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif s.count(",") == 1 and len(s.split(",")[1]) <= 2:
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


class ExtractionService:
    def __init__(self, gemini: GeminiClient):
        self.gemini = gemini

    def extract(self, text: str) -> dict:
        try:
            response = self.gemini.generate(EXTRACT_INVOICE, text[:30000], schema=InvoiceFields)
            return InvoiceFields.model_validate_json(response).model_dump(mode="json")
        except GeminiUnavailable:
            pass
        except (GeminiError, ValidationError):
            log.warning("Gemini invoice extraction failed. Using regex extraction.")
        return self._heuristic(text)

    def _heuristic(self, text: str) -> dict:
        def find(pattern):
            m = re.search(pattern, text, re.I)
            return m.group(1).strip() if m else None

        currency = find(r"\b(USD|EUR|GBP|BDT|INR|CAD|AUD)\b")
        if not currency:
            for sym, code in (("$", "USD"), ("€", "EUR"), ("£", "GBP"), ("৳", "BDT")):
                if sym in text:
                    currency = code
                    break
        data = {
            "invoice_number": find(r"invoice\s*(?:no\.?|number|#)?\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/]{2,})"),
            "invoice_date": find(r"(?:invoice\s*)?date\s*[:]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})"),
            "supplier_name": find(r"(?:supplier|vendor|from)\s*[:]\s*(.+)"),
            "customer_name": find(r"(?:customer|bill\s*to|client)\s*[:]\s*(.+)"),
            "subtotal": to_number(find(r"sub\s*-?total[^\d\n]*" + _NUM)),
            "tax": to_number(find(r"(?:tax|vat|gst)[^\d\n]*" + _NUM)),
            "total": to_number(find(r"(?<!sub)(?<!sub )total(?:\s*due|\s*amount)?[^\d\n]*" + _NUM)),
            "currency": currency,
            "line_items": [],
        }
        data["uncertain_fields"] = [k for k, v in data.items() if k != "line_items" and v is None] + ["line_items"]
        return data
