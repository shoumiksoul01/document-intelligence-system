"""PDF processing: text layer first, OCR only for pages that need it.

Pages are handled one at a time so a 1000-page file never has to sit in memory,
and a single bad page does not fail the whole document.
"""
import os
import re
import subprocess
import tempfile
from typing import Callable, Iterator, Optional

import cv2
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.config import settings
from .image_ocr import installed_languages, ocr_array
from .types import PageResult, ProcessingError


# A Bangla vowel sign or hasanta belongs after a consonant, so it can never begin a word.
_ORPHAN_SIGN = re.compile(r"(?<!\S)[\u09be-\u09cd]")


def has_broken_bangla(text: str) -> bool:
    """True when a text layer holds Bangla in drawing order instead of typing order."""
    return len(_ORPHAN_SIGN.findall(text)) >= 2


def open_pdf(path: str) -> PdfReader:
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            # Many "encrypted" PDFs only use an empty user password.
            if not reader.decrypt(""):
                raise ProcessingError("PDF is password protected")
        if len(reader.pages) == 0:
            raise ProcessingError("PDF has no pages")
        return reader
    except ProcessingError:
        raise
    except (PdfReadError, ValueError, OSError, KeyError, AttributeError) as e:
        raise ProcessingError(f"Corrupted PDF: {e}")


def page_count(path: str) -> int:
    return len(open_pdf(path).pages)


def render_page(path: str, page_number: int, dpi: Optional[int] = None):
    """Render one page (1-based) to a BGR image using poppler's pdftoppm."""
    dpi = dpi or settings.ocr_dpi
    with tempfile.TemporaryDirectory() as tmp:
        prefix = os.path.join(tmp, "p")
        try:
            subprocess.run(
                ["pdftoppm", "-r", str(dpi), "-f", str(page_number), "-l", str(page_number),
                 "-png", "-singlefile", path, prefix],
                check=True, capture_output=True, timeout=120,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as e:
            raise ProcessingError(f"Could not render page {page_number}: {e}")
        img = cv2.imread(prefix + ".png")
        if img is None:
            raise ProcessingError(f"Could not render page {page_number}")
        return img


def process_page(reader: PdfReader, path: str, page_number: int) -> PageResult:
    """Extract one page. Falls back to OCR when the text layer is missing/too short."""
    text = ""
    try:
        text = (reader.pages[page_number - 1].extract_text() or "").strip()
    except Exception as e:  # a bad text layer should lead to OCR, not a crash
        text = ""
    unreadable = has_broken_bangla(text) and "ben" in installed_languages()
    if len(text) >= settings.min_text_chars and not unreadable:
        return PageResult(page_number=page_number, text=text, method="text_layer")
    try:
        result = ocr_array(render_page(path, page_number), page_number)
        return result
    except ProcessingError as e:
        return PageResult(page_number=page_number, text=text, method="ocr",
                          warnings=[f"Page failed: {e}"])


def iter_pages(path: str, on_progress: Optional[Callable[[int, int], None]] = None) -> Iterator[PageResult]:
    reader = open_pdf(path)
    total = len(reader.pages)
    for n in range(1, total + 1):
        yield process_page(reader, path, n)
        if on_progress:
            on_progress(n, total)


def process_pdf(path: str, on_progress: Optional[Callable[[int, int], None]] = None) -> list:
    return list(iter_pages(path, on_progress))
