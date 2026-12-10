"""Usage: python -m eval.evaluate eval/dataset   (dir with files + labels.json)
labels.json: {"file.pdf": {"invoice_number": "...", "total": 110.0, ...}}"""
import json
import sys
import time
from pathlib import Path

from app.processors.errors import ProcessingError
from app.services.extraction_service import ExtractionService
from app.services.ingestion_service import IngestionService

FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"]


def main(folder: str):
    root = Path(folder)
    labels = json.loads((root / "labels.json").read_text())
    ing, ext = IngestionService(), ExtractionService()
    ok = fail = correct = total_fields = 0
    times = []
    for name, truth in labels.items():
        t0 = time.perf_counter()
        try:
            text, _ = ing.extract(str(root / name), name.rsplit(".", 1)[-1])
            pred = ext.extract(text)
            ok += 1
        except ProcessingError:
            fail += 1
            continue
        finally:
            times.append(time.perf_counter() - t0)
        for f in FIELDS:
            if f in truth:
                total_fields += 1
                a, b = pred.get(f), truth[f]
                correct += (abs(float(a) - float(b)) < 0.01 if isinstance(b, (int, float)) and a is not None
                            else str(a).strip().lower() == str(b).strip().lower())
    n = ok + fail
    print(json.dumps({
        "documents": n, "success_rate": ok / n if n else 0, "failure_rate": fail / n if n else 0,
        "field_accuracy": correct / total_fields if total_fields else 0,
        "avg_seconds_per_doc": sum(times) / len(times) if times else 0,
    }, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
