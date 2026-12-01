"""XLSX / XLS / CSV parsing with pandas. Every sheet becomes one 'page'."""
import csv

import pandas as pd
from charset_normalizer import from_path

from .types import PageResult, ProcessingError

MAX_PREVIEW_ROWS = 100000


def _frame_to_text(df: pd.DataFrame) -> str:
    return df.to_csv(index=False, sep="\t")


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.dropna(how="all").dropna(axis=1, how="all")
    df.columns = [str(c).strip() for c in df.columns]
    return df.fillna("")


def _rows(df: pd.DataFrame) -> list:
    return df.astype(object).where(df.notna(), None).to_dict(orient="records")


def process_excel(path: str, file_type: str):
    """Return (pages, tables). Handles multiple sheets, empty sheets and corrupt workbooks."""
    engine = "openpyxl" if file_type == "xlsx" else "xlrd"
    try:
        sheets = pd.read_excel(path, sheet_name=None, header=0, dtype=object, engine=engine)
    except Exception as e:
        raise ProcessingError(f"Corrupted or unreadable {file_type.upper()} file: {e}")
    if not sheets:
        raise ProcessingError("Workbook has no sheets")

    pages, tables = [], {}
    for i, (name, df) in enumerate(sheets.items(), start=1):
        df = _clean(df)
        if df.empty:
            pages.append(PageResult(i, "", "spreadsheet", label=str(name), warnings=["Empty sheet"]))
            continue
        text = f"[Sheet: {name}]\n" + _frame_to_text(df)
        pages.append(PageResult(i, text, "spreadsheet", label=str(name)))
        tables[str(name)] = _rows(df)
    return pages, tables


def _sniff(path: str, encoding: str) -> str:
    with open(path, "r", encoding=encoding, errors="replace", newline="") as f:
        sample = f.read(8192)
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def process_csv(path: str):
    match = from_path(path).best()
    encoding = match.encoding if match else "utf-8"
    delimiter = _sniff(path, encoding)
    try:
        df = pd.read_csv(path, sep=delimiter, encoding=encoding, dtype=object,
                         on_bad_lines="warn", engine="python")
    except Exception as e:
        raise ProcessingError(f"Corrupted or unreadable CSV file: {e}")
    df = _clean(df)
    if df.empty:
        raise ProcessingError("CSV contains no data")
    page = PageResult(1, _frame_to_text(df), "spreadsheet", label="csv")
    if encoding.lower() not in ("utf-8", "ascii"):
        page.warnings.append(f"Detected encoding {encoding}")
    return [page], {"csv": _rows(df)}
