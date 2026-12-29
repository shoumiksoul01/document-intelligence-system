from dataclasses import dataclass, field
from typing import Optional


class ProcessingError(Exception):
    """Raised when a file cannot be processed (corrupted, unsupported, empty)."""


@dataclass
class PageResult:
    page_number: int                      # 1-based (sheet index for spreadsheets)
    text: str
    method: str                           # text_layer | ocr | spreadsheet
    label: Optional[str] = None           # sheet name
    ocr_confidence: Optional[float] = None
    warnings: list = field(default_factory=list)
    unsure: list = field(default_factory=list)   # words with digits that OCR read with doubt


@dataclass
class ExtractedDocument:
    file_type: str                        # pdf | image | xlsx | xls | csv
    pages: list
    warnings: list = field(default_factory=list)
    tables: dict = field(default_factory=dict)   # sheet name -> list of row dicts (spreadsheets)

    @property
    def full_text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text)
