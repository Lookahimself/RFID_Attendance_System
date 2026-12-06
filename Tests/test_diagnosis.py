"""What the reader's version byte tells the owner."""

from attendance.diagnosis import chip_name, reader_problem


def test_known_chips_and_noise():
    assert chip_name("92") == "MFRC522 v2.0" and chip_name("12") == "MFRC522 clone"
    assert chip_name("82") == "MFRC522 clone"  # this owner's module, verified by write/read-back
    assert chip_name("7F") is None and chip_name("FF") is None


def test_problem_text_matches_the_code():
    assert "غير ملحومة" in reader_problem("FF") and "غير ملحومة" in reader_problem("0")
    assert "يعيد التهيئة" in reader_problem("92")
    assert "متقطع" in reader_problem("7F")
