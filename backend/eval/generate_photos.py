"""Make invented "phone photos" from the clean Mushak scans: the page at an angle on a table, unevenly lit,
slightly soft and saved as a JPEG.

    python -m eval.generate_mushak --n 16 --out ../data/mushak
    python -m eval.generate_photos --data ../data/mushak --out ../data/photos

These are easier than real photos (flat paper, no fingers, no glare), so treat results as an upper bound.
"""
import argparse
import json
import os
import random

import cv2
import numpy as np
from PIL import Image


def photograph(page: Image.Image, rng: random.Random) -> Image.Image:
    paper = np.array(page.convert("RGB"), dtype=np.float32)
    h, w = paper.shape[:2]
    margin = int(0.12 * max(h, w))
    size = (w + 2 * margin, h + 2 * margin)
    jitter = lambda limit: rng.uniform(-limit, limit)
    corners = [(0, 0), (w, 0), (w, h), (0, h)]
    moved = np.float32([(x + margin + jitter(0.07 * w), y + margin + jitter(0.05 * h)) for x, y in corners])
    matrix = cv2.getPerspectiveTransform(np.float32(corners), moved)

    noise = np.random.default_rng(rng.randrange(2 ** 32))
    table = np.array([rng.uniform(45, 140) for _ in range(3)], dtype=np.float32)
    scene = np.full((size[1], size[0], 3), table, dtype=np.float32) + noise.normal(0, 6, (size[1], size[0], 1))
    mask = cv2.warpPerspective(np.ones((h, w), np.float32), matrix, size)[..., None]
    scene = cv2.warpPerspective(paper, matrix, size) * mask + scene * (1 - mask)

    across = np.linspace(rng.uniform(0.72, 1.0), rng.uniform(0.72, 1.0), size[0])
    down = np.linspace(rng.uniform(0.85, 1.0), rng.uniform(0.85, 1.0), size[1])
    scene *= np.outer(down, across)[..., None]
    scene = cv2.GaussianBlur(scene, (0, 0), rng.uniform(0.5, 1.0)) + noise.normal(0, 3, scene.shape)
    return Image.fromarray(np.clip(scene, 0, 255).astype(np.uint8))


def write_photos(data: str, out: str, seed: int = 42) -> dict:
    with open(os.path.join(data, "labels.json"), encoding="utf-8") as f:
        source = json.load(f)
    labels = {}
    for rel, truth in source.items():
        folder, name = rel.split("/")
        if not folder.endswith("_scan_clean"):
            continue
        target = f"{folder.removesuffix('_scan_clean')}_photo/{os.path.splitext(name)[0]}.jpg"
        os.makedirs(os.path.dirname(os.path.join(out, target)), exist_ok=True)
        with Image.open(os.path.join(data, rel)) as page:
            photograph(page, random.Random(f"{seed}/{rel}")).save(os.path.join(out, target), quality=75)
        labels[target] = truth
    with open(os.path.join(out, "labels.json"), "w", encoding="utf-8") as f:
        json.dump(labels, f, indent=1, ensure_ascii=False)
    return labels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="../data/mushak")
    ap.add_argument("--out", default="../data/photos")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    print(f"Made {len(write_photos(a.data, a.out, a.seed))} photos in {a.out}")


if __name__ == "__main__":
    main()
