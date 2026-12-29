import json
import random

import numpy as np
from PIL import Image

from eval.generate_photos import photograph, write_photos


def page():
    return Image.new("RGB", (600, 800), "white")


def test_the_page_lies_at_an_angle_on_a_darker_table():
    photo = np.array(photograph(page(), random.Random(1)).convert("L"), dtype=int)
    h, w = photo.shape
    assert h > 800 and w > 600
    corners = [photo[:20, :20], photo[:20, -20:], photo[-20:, :20], photo[-20:, -20:]]
    assert max(c.mean() for c in corners) < photo[h // 2, w // 2] - 40


def test_the_same_seed_gives_the_same_photo():
    a, b = photograph(page(), random.Random(3)), photograph(page(), random.Random(3))
    assert np.array_equal(np.array(a), np.array(b))


def test_photos_are_made_from_the_clean_scans_with_their_labels(tmp_path):
    source, out = tmp_path / "in", tmp_path / "out"
    (source / "bn_scan_clean").mkdir(parents=True)
    page().save(source / "bn_scan_clean" / "mk_000.png")
    (source / "labels.json").write_text(json.dumps({"bn_scan_clean/mk_000.png": {"total": "5"},
                                                     "bn_digital/mk_000.pdf": {"total": "5"}}), encoding="utf-8")
    labels = write_photos(str(source), str(out), seed=1)
    assert labels == {"bn_photo/mk_000.jpg": {"total": "5"}}
    assert (out / "bn_photo" / "mk_000.jpg").exists() and (out / "labels.json").exists()
