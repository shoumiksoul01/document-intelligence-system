"""Find the sheet of paper in a photo and square it up."""
import cv2
import numpy as np

SEARCH_SIDE = 800          # the edges are looked for on a small copy
PAGE_SHARE = (0.25, 0.95)  # of the picture; more than this is a scan that is already all page
BRIGHTER_BY = 30           # paper must stand out this much from what is around it
EDGE_REACH = 6             # pixels either side of an edge: a sheet ends sharply, a shadow fades


def flatten_page(img: np.ndarray) -> np.ndarray:
    """The page cut out of a photo and seen straight on. The image itself when no page clearly stands out."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    corners = _find_page(gray)
    if corners is None:
        return img
    tl, tr, br, bl = corners
    width = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    height = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    target = np.float32([(0, 0), (width - 1, 0), (width - 1, height - 1), (0, height - 1)])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(corners, target), (width, height),
                               flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _find_page(gray: np.ndarray):
    """Corners (top left, top right, bottom right, bottom left) of a bright four-sided sheet, or None."""
    scale = min(1.0, SEARCH_SIDE / max(gray.shape))
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    _, bright = cv2.threshold(cv2.GaussianBlur(small, (5, 5), 0), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    outline = max(contours, key=cv2.contourArea)
    share = cv2.contourArea(outline) / small.size
    quad = cv2.approxPolyDP(outline, 0.02 * cv2.arcLength(outline, True), True)
    if not PAGE_SHARE[0] <= share <= PAGE_SHARE[1] or len(quad) != 4 or not cv2.isContourConvex(quad):
        return None
    inside = cv2.drawContours(np.zeros_like(small), [quad], 0, 255, -1) > 0
    if np.median(small[inside]) - np.median(small[~inside]) < BRIGHTER_BY or not _edges_are_sharp(small, quad):
        return None
    points = quad.reshape(4, 2).astype(np.float32)
    total, difference = points.sum(axis=1), points[:, 1] - points[:, 0]
    corners = np.float32([points[total.argmin()], points[difference.argmin()],
                          points[total.argmax()], points[difference.argmax()]])
    return corners / scale


def _edges_are_sharp(small: np.ndarray, quad: np.ndarray) -> bool:
    """Every side that lies within the picture must be a step in brightness, not a gradual change."""
    points = quad.reshape(4, 2).astype(np.float32)
    centre, (h, w) = points.mean(axis=0), small.shape
    for start, end in zip(points, np.roll(points, -1, axis=0)):
        along = end - start
        normal = np.array([along[1], -along[0]]) / (np.linalg.norm(along) or 1)
        if np.dot(normal, (start + end) / 2 - centre) < 0:
            normal = -normal
        steps = []
        for t in np.linspace(0.1, 0.9, 25):
            (xi, yi), (xo, yo) = (np.rint(start + t * along + d * EDGE_REACH * normal).astype(int) for d in (-1, 1))
            if 0 <= xi < w and 0 <= yi < h and 0 <= xo < w and 0 <= yo < h:
                steps.append(int(small[yi, xi]) - int(small[yo, xo]))
        if steps and np.median(steps) < BRIGHTER_BY:
            return False
    return True
