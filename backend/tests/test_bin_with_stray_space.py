from app.extraction.extractor import _bin_on_page


def test_a_space_that_ocr_put_inside_a_bin_does_not_hide_it():
    assert _bin_on_page("9999178700202", "BIN of registered person: 99991 7870-0202")


def test_digits_spread_over_two_lines_are_not_a_bin():
    assert not _bin_on_page("9999178700202", "99991\n7870-0202")


def test_a_longer_number_is_not_a_bin():
    assert not _bin_on_page("9999178700202", "99999178700202 5")
