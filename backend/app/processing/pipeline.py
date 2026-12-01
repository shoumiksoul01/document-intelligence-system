"""Single entry point: route a file to the right parser."""
from typing import Callable, Optional

from .detect import detect_file_type
from .image_ocr import process_image
from .pdf import process_pdf
from .spreadsheet import process_csv, process_excel
from .types import ExtractedDocument, ProcessingError


def process_file(path: str, on_progress: Optional[Callable[[int, int], None]] = None) -> ExtractedDocument:
    file_type = detect_file_type(path)
    tables = {}
    if file_type == "pdf":
        pages = process_pdf(path, on_progress)
    elif file_type == "image":
        pages = process_image(path)
    elif file_type in ("xlsx", "xls"):
        pages, tables = process_excel(path, file_type)
    else:
        pages, tables = process_csv(path)

    warnings = [w for p in pages for w in p.warnings]
    if not any(p.text.strip() for p in pages):
        raise ProcessingError("No readable content found in file")
    return ExtractedDocument(file_type=file_type, pages=pages, warnings=warnings, tables=tables)
