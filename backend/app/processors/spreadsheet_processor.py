import pandas as pd

from app.processors.errors import ProcessingError


def extract_spreadsheet(path: str) -> tuple[str, int]:
    """All sheets of XLSX/XLS, or a CSV, rendered to text for extraction + search."""
    try:
        if path.lower().endswith(".csv"):
            sheets = {"csv": pd.read_csv(path, dtype=str, keep_default_na=False, encoding_errors="replace")}
        else:
            sheets = pd.read_excel(path, sheet_name=None, dtype=str, keep_default_na=False)
    except Exception as e:
        raise ProcessingError(f"Corrupted or unreadable spreadsheet: {e}")
    parts = []
    for name, df in sheets.items():
        parts.append(f"--- sheet: {name} ---\n{df.to_csv(index=False)}")
    return "\n".join(parts), len(sheets)
