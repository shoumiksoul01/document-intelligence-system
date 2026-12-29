import cv2
import numpy as np

from app.processing.page import flatten_page


def photo(corners, table=60, size=(1200, 1400)):
    """A white sheet with a black mark near its top left corner, seen at the given corners."""
    img = np.full((size[1], size[0]), table, np.uint8)
    cv2.fillConvexPoly(img, np.int32(corners), 235)
    x, y = corners[0]
    cv2.rectangle(img, (x + 80, y + 80), (x + 200, y + 120), 0, -1)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def test_an_angled_page_is_cut_out_and_squared_up():
    flat = flatten_page(photo([(180, 140), (1040, 190), (1100, 1260), (120, 1220)]))
    h, w = flat.shape[:2]
    assert 900 < w < 1020 and 1050 < h < 1130
    assert min(flat[8, 8].mean(), flat[8, w - 9].mean(), flat[h - 9, 8].mean(), flat[h - 9, w - 9].mean()) > 200


def test_a_scan_that_is_all_page_is_left_alone():
    img = np.full((1400, 1000, 3), 250, np.uint8)
    cv2.putText(img, "TAX INVOICE", (100, 200), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 3)
    cv2.rectangle(img, (100, 300), (900, 700), (0, 0, 0), 3)
    assert flatten_page(img) is img


def test_a_small_bright_box_on_a_dark_background_is_not_taken_for_the_page():
    img = photo([(100, 100), (500, 100), (500, 400), (100, 400)])
    assert flatten_page(img) is img


def test_a_shadow_across_the_page_is_not_taken_for_its_edge():
    """One side of a scan lit much less than the other: cutting at the shadow would lose text."""
    ramp = np.linspace(0.3, 1.0, 1200)[None, :, None]
    img = (np.full((900, 1200, 3), 250.0) * ramp).astype(np.uint8)
    assert flatten_page(img) is img
