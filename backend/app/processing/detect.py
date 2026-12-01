"""Detect the real file type from content, not from the file extension."""
import os
import zipfile

from .types import ProcessingError

SUPPORTED_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv"}
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def detect_file_type(path: str) -> str:
    """Return pdf | image | xlsx | xls | csv. Raises ProcessingError if unsupported."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in SUPPORTED_EXT:
        raise ProcessingError(f"Unsupported file extension: {ext or '(none)'}")
    if os.path.getsize(path) == 0:
        raise ProcessingError("File is empty")

    with open(path, "rb") as f:
        head = f.read(16)

    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"\x89PNG") or head[:3] == b"\xff\xd8\xff" or head[:4] in (b"II*\x00", b"MM\x00*"):
        return "image"
    if head.startswith(OLE_MAGIC):
        return "xls"
    if head.startswith(b"PK"):
        try:
            with zipfile.ZipFile(path) as z:
                if any(n.startswith("xl/") for n in z.namelist()):
                    return "xlsx"
        except zipfile.BadZipFile:
            raise ProcessingError("Corrupted spreadsheet archive")
        raise ProcessingError("ZIP file is not an Excel workbook")
    if ext == ".csv":
        return "csv"
    raise ProcessingError(f"File content does not match its extension ({ext})")
