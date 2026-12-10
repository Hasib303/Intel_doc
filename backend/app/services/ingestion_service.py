from app.processors.errors import ProcessingError
from app.processors.image_processor import extract_image
from app.processors.pdf_processor import extract_pdf
from app.processors.spreadsheet_processor import extract_spreadsheet

_DISPATCH = {
    "pdf": extract_pdf,
    "jpg": extract_image, "jpeg": extract_image, "png": extract_image, "tif": extract_image, "tiff": extract_image,
    "xlsx": extract_spreadsheet, "xls": extract_spreadsheet, "csv": extract_spreadsheet,
}


class IngestionService:
    def extract(self, path: str, file_type: str) -> tuple[str, int]:
        fn = _DISPATCH.get(file_type.lower())
        if not fn:
            raise ProcessingError(f"Unsupported file type: {file_type}")
        text, pages = fn(path)
        if len("".join(c for c in text if c.isalnum())) < 5:
            raise ProcessingError("No readable text found (blank or very poor quality)")
        return text, pages
