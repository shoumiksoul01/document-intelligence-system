"""Image preprocessing and OCR (Tesseract)."""
import re
from functools import lru_cache
from typing import NamedTuple

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings
from .page import flatten_page
from .types import PageResult, ProcessingError

MIN_SIDE = 1000  # upscale small images; Tesseract works best around 300 DPI
SKEW_SIDE = 800  # the tilt is measured on a copy this large, which is enough and much faster
UNSURE_BELOW = 80     # clean English pages score 82-95, pages with Bangla on them 30-70
BANGLA_PAGE_MODE = 4  # Tesseract reads Bangla forms better as one column of mixed text sizes than as one block
BANGLA_SHARE = 0.1    # less Bangla than this in the second reading means it was an English page after all
UNSURE_WORD = 80      # below this a number, BIN or date is worth comparing with the paper

# A rough scan is full of single dark and light dots. Tesseract 5.5 drops whole Bangla lines from such a page,
# and smoothing brings them back. A clean page reads worse smoothed, so only grainy ones are.
GRAINY = 0.8          # clean pages score under 0.2, rough scans over 1.7
SMOOTHING = 0.9       # radius of the Gaussian blur

# A serial such as CH-২০২৬-২৭২৫ has Latin letters in front of Bangla digits. The Bangla reading turns the letters
# into digits (07-২০২৬-২৭২৫), so the prefix of a word of this shape is read again in English.
_MIXED_SERIAL = re.compile(r"^(?P<head>[^\s-]{1,6}?[-/]+)(?P<rest>[০-৯]+(?:[-/][০-৯]+)*)$")
_LATIN_PREFIX = re.compile(r"^([A-Z]{2,6}[-/])")    # with its separator, which may have been misread as well


class Word(NamedTuple):
    text: str
    confidence: float
    box: tuple  # left, top, width, height in the prepared image


def preprocess(img: np.ndarray) -> np.ndarray:
    """Cut out a photographed page, grayscale, upscale, deskew, even out the lighting and remove table borders from a page image. A grainy page is smoothed as well.

    The page stays grayscale: Tesseract reads the soft edges of letters, which matters a lot for Bangla.
    """
    img = flatten_page(img)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    grain = _grain(gray)
    h, w = gray.shape[:2]
    if max(h, w) < MIN_SIDE:
        scale = MIN_SIDE / max(h, w)
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    page = _remove_ruling_lines(_flatten_lighting(_deskew(gray)))
    return cv2.GaussianBlur(page, (0, 0), SMOOTHING) if grain > GRAINY else page


def _grain(gray: np.ndarray) -> float:
    """How far the blank paper is, on average, from a despeckled copy of itself."""
    paper = gray > np.median(gray) - 40    # most of a page is paper
    return float(cv2.absdiff(gray, cv2.medianBlur(gray, 3))[paper].mean()) if paper.any() else 0.0


def _flatten_lighting(gray: np.ndarray) -> np.ndarray:
    """Divide by the estimated paper colour, so shadows in a photo become white again."""
    paper = cv2.medianBlur(cv2.dilate(gray, np.ones((7, 7), np.uint8)), 31)    # the dilation wipes out the text
    return cv2.divide(gray, paper, scale=255)


def _remove_ruling_lines(gray: np.ndarray) -> np.ndarray:
    """Paint over table borders. With them in place Tesseract loses most of the text inside the cells."""
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    h, w = ink.shape[:2]
    lines = np.zeros_like(ink)
    # Longer than any stroke of a letter, so only rules survive the opening.
    # Bangla joins the letters of a word with a bar along the top, so a horizontal rule must be much longer than a word.
    for size in ((max(200, w // 6), 1), (1, max(60, h // 40))):
        lines |= cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, size))
    cleaned = gray.copy()
    cleaned[cv2.dilate(lines, np.ones((3, 3), np.uint8)) > 0] = 255
    return cleaned


def _deskew(gray: np.ndarray) -> np.ndarray:
    angle = _tilt(gray)
    if abs(angle) < 0.3:    # turning softens the letters, so a page that is as good as level is left alone
        return gray
    h, w = gray.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _tilt(gray: np.ndarray) -> float:
    """The turn, in degrees, that levels the text: the one at which rows of ink and gaps between them stand out most.

    Judging by the outline of all the ink instead lets one stamp or speck near a corner decide the answer.
    """
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    if cv2.countNonZero(ink) < 50:
        return 0.0
    scale = min(1.0, SKEW_SIDE / max(ink.shape))
    ink = cv2.resize(ink, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    h, w = ink.shape

    def sharpness(angle: float) -> float:
        m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        rows = cv2.warpAffine(ink, m, (w, h), flags=cv2.INTER_LINEAR).sum(axis=1, dtype=np.float64)
        return float((np.diff(rows) ** 2).sum())

    rough = max(np.arange(-15, 15.1, 0.5), key=sharpness)    # a steeper tilt than this is not corrected
    return float(max(np.arange(rough - 0.5, rough + 0.51, 0.1), key=sharpness))


def ocr_array(img: np.ndarray, page_number: int = 1) -> PageResult:
    """OCR a BGR/gray numpy image. Returns text and mean word confidence (0-100)."""
    prepared = preprocess(img)
    text, mean_conf, words = _read(prepared, settings.ocr_langs)
    # Reading English pages with the Bangla pack too loses some accuracy, so only pages that need it get it.
    if mean_conf < UNSURE_BELOW and _can_read(settings.ocr_bangla_langs):
        second_text, second_conf, second_words = _read(prepared, settings.ocr_bangla_langs, BANGLA_PAGE_MODE)
        if _bangla_share(second_text) >= BANGLA_SHARE:
            text, words = _repair_serials(prepared, second_text, second_words)
            mean_conf = second_conf

    warnings = []
    if not text:
        warnings.append("No text detected")
    elif mean_conf < 60:
        warnings.append(f"Low OCR confidence ({mean_conf})")
    return PageResult(page_number=page_number, text=text, method="ocr",
                      ocr_confidence=mean_conf, warnings=warnings,
                      unsure=[w.text for w in words if w.confidence < UNSURE_WORD and any(c.isdigit() for c in w.text)])


def _read(prepared: np.ndarray, lang: str, page_mode: int = 6) -> tuple:
    """One Tesseract pass. Returns (text with one line per printed line, mean word confidence, words)."""
    try:
        data = pytesseract.image_to_data(
            prepared, lang=lang, config=f"--psm {page_mode}", output_type=pytesseract.Output.DICT
        )
    except pytesseract.TesseractError as e:
        raise ProcessingError(f"OCR failed: {e}")

    words, lines = [], {}
    for i, word in enumerate(data["text"]):
        word = word.strip()
        conf = float(data["conf"][i])
        if not word or conf < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
        words.append(Word(word, conf, tuple(data[k][i] for k in ("left", "top", "width", "height"))))

    text = "\n".join(" ".join(ws) for _, ws in sorted(lines.items()))
    mean = round(sum(w.confidence for w in words) / len(words), 1) if words else 0.0
    return text, mean, words


def _read_word(prepared: np.ndarray, box: tuple, lang: str) -> str:
    """Read the piece of the page inside one word's box, as a single line."""
    left, top, width, height = box
    crop = prepared[max(0, top - 8):top + height + 8, max(0, left - 8):left + width + 8]
    try:
        return pytesseract.image_to_string(crop, lang=lang, config="--psm 7").strip()
    except pytesseract.TesseractError:
        return ""  # the first reading stands


def _repair_serials(prepared: np.ndarray, text: str, words: list) -> tuple:
    """Returns the text and the words with each mixed serial's prefix put right."""
    words = list(words)
    for i, word in enumerate(words):
        m = _MIXED_SERIAL.match(word.text)
        # A head of Bangla characters and one separator (২০২৬/, ঢাকা-) was read by the right pack already.
        if not m or all("\u0980" <= c <= "\u09ff" for c in m["head"][:-1]):
            continue
        english = _LATIN_PREFIX.match(_read_word(prepared, word.box, settings.ocr_langs))
        if english:
            words[i] = word._replace(text=english[1] + m["rest"])
            text = text.replace(word.text, words[i].text)
    return text, words


@lru_cache(maxsize=1)
def installed_languages() -> frozenset:
    try:
        return frozenset(pytesseract.get_languages())
    except (pytesseract.TesseractError, pytesseract.TesseractNotFoundError):
        return frozenset()


def _can_read(langs: str) -> bool:
    return bool(langs) and set(langs.split("+")) <= installed_languages()


def _bangla_share(text: str) -> float:
    """Share of the letters that are Bangla."""
    letters = [c for c in text if c.isalpha()]
    return sum("\u0980" <= c <= "\u09ff" for c in letters) / len(letters) if letters else 0.0


def load_image(path: str) -> list:
    """Load an image file (multi-frame TIFF supported) as a list of BGR arrays."""
    try:
        frames = []
        with Image.open(path) as im:
            n = getattr(im, "n_frames", 1)
            for i in range(n):
                im.seek(i)
                upright = ImageOps.exif_transpose(im)      # phones note the rotation instead of turning the pixels
                frames.append(cv2.cvtColor(np.array(upright.convert("RGB")), cv2.COLOR_RGB2BGR))
        return frames
    except (UnidentifiedImageError, OSError, ValueError) as e:
        raise ProcessingError(f"Corrupted or unreadable image: {e}")


def process_image(path: str) -> list:
    return [ocr_array(frame, i + 1) for i, frame in enumerate(load_image(path))]
