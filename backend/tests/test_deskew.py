"""Straightening a page: a straight page stays as it is, a tilted one is turned back."""
import cv2
import numpy as np
import pytest

from app.processing import image_ocr


def page_of_text(mark=None):
    img = np.full((1400, 1000), 255, np.uint8)
    for i in range(18):
        cv2.putText(img, "Item description 120 pcs 4,500.00"[: 20 + i % 14], (90, 140 + 60 * i),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 2)
    if mark:                                   # a stamp, a signature or a speck of dirt away from the text
        cv2.circle(img, mark, 6, 0, -1)
    return img


def tilted(img, degrees):
    h, w = img.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)


def tilt_left(img):
    """How far the text is still off level, in degrees, judged by how sharply the rows stand out."""
    ink = 255 - img

    def sharpness(a):
        rows = tilted(255 - ink, a).astype(np.float64)
        return (np.diff((255 - rows).sum(axis=1)) ** 2).sum()

    return max(np.arange(-4, 4.05, 0.1), key=sharpness)


@pytest.mark.parametrize("mark", [(960, 1340), (940, 60), (30, 1370)])
def test_a_straight_page_is_not_turned_by_a_mark_near_a_corner(mark):
    page = page_of_text(mark)

    assert np.array_equal(image_ocr._deskew(page), page)


@pytest.mark.parametrize("degrees", [-2.5, 1.2, 3.0])
def test_a_tilted_page_is_turned_level(degrees):
    fixed = image_ocr._deskew(tilted(page_of_text((960, 1340)), degrees))

    assert abs(tilt_left(fixed)) <= 0.3
