"""Image preprocessing and OCR (Tesseract)."""
import cv2
import numpy as np
import pytesseract
from PIL import Image, UnidentifiedImageError

from app.core.config import settings
from .types import PageResult, ProcessingError

MIN_SIDE = 1000  # upscale small images; Tesseract works best around 300 DPI


def preprocess(img: np.ndarray) -> np.ndarray:
    """Grayscale, upscale, denoise, deskew, binarize and remove table borders from a page image."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = gray.shape[:2]
    if max(h, w) < MIN_SIDE:
        scale = MIN_SIDE / max(h, w)
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.fastNlMeansDenoising(gray, None, h=12, templateWindowSize=7, searchWindowSize=21)
    gray = _deskew(gray)
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
    return _remove_ruling_lines(binary)


def _remove_ruling_lines(binary: np.ndarray) -> np.ndarray:
    """Paint over table borders. With them in place Tesseract loses most of the text inside the cells."""
    ink = cv2.bitwise_not(binary)
    h, w = ink.shape[:2]
    lines = np.zeros_like(ink)
    # Longer than any stroke of a letter, so only rules survive the opening.
    for size in ((max(60, w // 25), 1), (1, max(60, h // 40))):
        lines |= cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, size))
    cleaned = binary.copy()
    cleaned[cv2.dilate(lines, np.ones((3, 3), np.uint8)) > 0] = 255
    return cleaned


def _deskew(gray: np.ndarray) -> np.ndarray:
    inv = cv2.bitwise_not(gray)
    _, bw = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(bw > 0))
    if len(coords) < 50:
        return gray
    angle = cv2.minAreaRect(coords)[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    if abs(angle) < 0.3 or abs(angle) > 15:   # ignore noise and implausible rotations
        return gray
    h, w = gray.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def ocr_array(img: np.ndarray, page_number: int = 1) -> PageResult:
    """OCR a BGR/gray numpy image. Returns text and mean word confidence (0-100)."""
    prepared = preprocess(img)
    try:
        data = pytesseract.image_to_data(
            prepared, lang=settings.ocr_langs, config="--psm 6", output_type=pytesseract.Output.DICT
        )
    except pytesseract.TesseractError as e:
        raise ProcessingError(f"OCR failed: {e}")

    words, confs, lines = [], [], {}
    for i, word in enumerate(data["text"]):
        word = word.strip()
        conf = float(data["conf"][i])
        if not word or conf < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
        confs.append(conf)
        words.append(word)

    text = "\n".join(" ".join(ws) for _, ws in sorted(lines.items()))
    mean_conf = round(sum(confs) / len(confs), 1) if confs else 0.0
    warnings = []
    if not words:
        warnings.append("No text detected")
    elif mean_conf < 60:
        warnings.append(f"Low OCR confidence ({mean_conf})")
    return PageResult(page_number=page_number, text=text, method="ocr",
                      ocr_confidence=mean_conf, warnings=warnings)


def load_image(path: str) -> list:
    """Load an image file (multi-frame TIFF supported) as a list of BGR arrays."""
    try:
        frames = []
        with Image.open(path) as im:
            n = getattr(im, "n_frames", 1)
            for i in range(n):
                im.seek(i)
                frames.append(cv2.cvtColor(np.array(im.convert("RGB")), cv2.COLOR_RGB2BGR))
        return frames
    except (UnidentifiedImageError, OSError, ValueError) as e:
        raise ProcessingError(f"Corrupted or unreadable image: {e}")


def process_image(path: str) -> list:
    return [ocr_array(frame, i + 1) for i, frame in enumerate(load_image(path))]
