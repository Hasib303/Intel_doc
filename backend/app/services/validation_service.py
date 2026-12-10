from app.core.config import settings

REQUIRED = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"]


def _issue(code, field, message, severity="error"):
    return {"code": code, "field": field, "severity": severity, "message": message}


class ValidationService:
    """Pure business rules (no DB access) -> easy to unit test."""

    def validate(self, d: dict, duplicate_ids: list[str] | None = None) -> list[dict]:
        tol = settings.amount_tolerance
        issues = []
        for f in REQUIRED:
            if d.get(f) in (None, ""):
                issues.append(_issue("missing_field", f, f"Missing required field: {f}"))
        for f in ("subtotal", "tax", "total"):
            v = d.get(f)
            try:
                if v is not None and float(v) < 0:
                    issues.append(_issue("negative_value", f, f"{f} is negative"))
            except (TypeError, ValueError):
                issues.append(_issue("invalid_number", f, f"{f} is not numeric"))
        if d.get("currency") and len(str(d["currency"])) != 3:
            issues.append(_issue("invalid_currency", "currency", "Currency must be a 3-letter ISO code"))

        def num(x):
            try:
                return None if x is None else float(x)
            except (TypeError, ValueError):
                return None

        sub, tax, total = num(d.get("subtotal")), num(d.get("tax")), num(d.get("total"))
        if None not in (sub, tax, total) and abs(sub + tax - total) > tol:
            issues.append(_issue("total_mismatch", "total", f"subtotal ({sub}) + tax ({tax}) != total ({total})"))

        items = d.get("line_items") or []
        line_sum = 0.0
        for i, it in enumerate(items, 1):
            qty, price, amt = num(it.get("quantity")), num(it.get("unit_price")), num(it.get("amount"))
            if None not in (qty, price, amt) and abs(qty * price - amt) > tol:
                issues.append(_issue("line_item_mismatch", f"line_items[{i}]", f"Line {i}: qty x price ({qty * price:.2f}) != amount ({amt})"))
            line_sum += amt or 0.0
        if items and sub is not None and abs(line_sum - sub) > tol:
            issues.append(_issue("subtotal_mismatch", "subtotal", f"Sum of line items ({line_sum:.2f}) != subtotal ({sub})"))
        if duplicate_ids:
            issues.append(_issue("duplicate_invoice", "invoice_number", f"Same invoice number + supplier already exists in {len(duplicate_ids)} document(s)"))
        for f in d.get("uncertain_fields") or []:
            if d.get(f) not in (None, ""):
                issues.append(_issue("uncertain_value", f, f"Extractor is unsure about {f}", "warning"))
        return issues

    @staticmethod
    def needs_review(issues: list[dict]) -> bool:
        return bool(issues)
