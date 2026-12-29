"""A grainy scan is smoothed before reading; a clean page is left sharp."""
import cv2
import numpy as np

from app.processing import image_ocr


def page_of_text():
    img = np.full((1400, 1000), 235, np.uint8)
    for i in range(18):
        cv2.putText(img, "Item description 120 pcs 4,500.00", (90, 140 + 60 * i), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 20, 2)
    return img


def grainy(img):
    noise = np.random.default_rng(1).normal(0, 22, img.shape)
    return np.clip(img + noise, 0, 255).astype(np.uint8)


def speckle(img):
    """Spread of the brightness on a piece of blank paper."""
    return float(img[1250:1380, 100:900].std())


def unsmoothed(img):
    return image_ocr._remove_ruling_lines(image_ocr._flatten_lighting(image_ocr._deskew(img)))


def test_grain_is_smoothed_away():
    scan = grainy(page_of_text())

    assert speckle(image_ocr.preprocess(scan)) < 0.6 * speckle(unsmoothed(scan))


def test_a_clean_page_is_left_sharp():
    page = page_of_text()

    assert np.array_equal(image_ocr.preprocess(page), unsmoothed(page))
