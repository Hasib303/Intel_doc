import fitz  # PyMuPDF
import pytesseract
from PIL import Image

from app.core.config import settings
from app.processors.errors import ProcessingError


def extract_pdf(path: str) -> tuple[str, int]:
    """Digital text per page; falls back to OCR for scanned pages."""
    try:
        doc = fitz.open(path)
    except Exception as e:
        raise ProcessingError(f"Corrupted or unreadable PDF: {e}")
    if doc.needs_pass:
        raise ProcessingError("PDF is password protected")
    parts = []
    for i, page in enumerate(doc):
        text = page.get_text().strip()
        if len(text) < settings.ocr_min_chars_per_page:
            try:
                pix = page.get_pixmap(dpi=200)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                text = pytesseract.image_to_string(img)
            except Exception:
                text = text or ""
        parts.append(f"--- page {i + 1} ---\n{text}")
    return "\n".join(parts), len(doc)
