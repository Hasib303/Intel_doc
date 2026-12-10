from app.services.validation_service import ValidationService

v = ValidationService()
OK = {"invoice_number": "INV-1", "invoice_date": "2026-01-01", "supplier_name": "A", "customer_name": "B",
      "subtotal": 100, "tax": 10, "total": 110, "currency": "USD",
      "line_items": [{"quantity": 2, "unit_price": 50, "amount": 100}], "uncertain_fields": []}


def codes(d, dups=None):
    return {i["code"] for i in v.validate(d, dups)}


def test_clean_invoice_has_no_issues():
    assert codes(OK) == set()


def test_missing_fields():
    assert "missing_field" in codes({**OK, "invoice_number": None})


def test_total_mismatch():
    assert "total_mismatch" in codes({**OK, "total": 999})


def test_line_item_and_subtotal_mismatch():
    bad = {**OK, "line_items": [{"quantity": 2, "unit_price": 50, "amount": 90}]}
    assert {"line_item_mismatch", "subtotal_mismatch"} <= codes(bad)


def test_duplicate_and_negative():
    assert "duplicate_invoice" in codes(OK, ["x"])
    assert "negative_value" in codes({**OK, "tax": -1})
