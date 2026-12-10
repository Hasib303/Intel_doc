import json
import re

from app.core.config import settings

PROMPT = """You extract invoice data from raw document text.
Return ONLY a JSON object with keys: invoice_number, invoice_date (YYYY-MM-DD), supplier_name,
customer_name, subtotal, tax, total (numbers), currency (ISO 4217), line_items
(list of {description, quantity, unit_price, amount}), uncertain_fields (list of keys you are unsure about).
Rules: use null for anything not clearly present. NEVER guess or invent values.
List a field in uncertain_fields if the text is ambiguous, garbled, or conflicting."""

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
    def extract(self, text: str) -> dict:
        if settings.anthropic_api_key:
            try:
                return self._llm(text)
            except Exception:
                pass  # fall back to heuristics; unknowns are flagged uncertain
        return self._heuristic(text)

    def _llm(self, text: str) -> dict:
        import anthropic

        client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        msg = client.messages.create(
            model=settings.llm_model, max_tokens=2000, system=PROMPT,
            messages=[{"role": "user", "content": text[:30000]}],
        )
        raw = re.sub(r"^```(?:json)?|```$", "", msg.content[0].text.strip()).strip()
        data = json.loads(raw)
        data["line_items"] = data.get("line_items") or []
        data["uncertain_fields"] = data.get("uncertain_fields") or []
        return data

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
