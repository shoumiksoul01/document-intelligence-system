from PIL import Image

from app.processing.image_ocr import load_image


def test_a_phone_photo_is_turned_the_way_it_was_held(tmp_path):
    """Phones often store the picture sideways and only note the rotation in the file."""
    path = tmp_path / "photo.jpg"
    exif = Image.Exif()
    exif[274] = 6                      # Orientation: rotate 90 degrees clockwise to view
    Image.new("RGB", (400, 200), "white").save(path, exif=exif)
    assert load_image(str(path))[0].shape[:2] == (400, 200)
