"""Test bộ dò lớp chữ rơi chữ của `anle` (vi_corpus.anle.defects, AL-10)."""

from vi_corpus.anle.defects import doc_defect, lone_consonant_count, unknown_rate

BROKEN = "Tại Bản án hình sự s thẩm số 41/2023/HSST ngày 01/01/2023 của Tòa án, các b cáo kháng cáo."
GOOD = "Căn cứ điểm b khoản 2 Điều 51; điểm c khoản 1, các điểm a, b, c và d Điều 52 Bộ luật Hình sự."


def test_lone_consonants_counts_dropped_vowels_not_legal_letters() -> None:
    """Từ phụ âm đơn lẻ do rơi chữ ("s thẩm", "b cáo") được đếm; "điểm b khoản", "a, b, c" thì không."""
    assert lone_consonant_count(BROKEN) == 2
    assert lone_consonant_count(GOOD) == 0


def test_doc_defect_triggers_on_page_with_two_lone_consonants() -> None:
    """Một trang có >= 2 từ phụ âm đơn lẻ làm cả bài bị coi là hỏng (defect_doc); bài sạch thì không."""
    assert doc_defect(["trang sạch hoàn toàn.", BROKEN]) == "defect_doc"
    assert doc_defect([GOOD, "Nội dung bình thường của bản án."]) is None


def test_unknown_rate_uses_nfc_and_vocab() -> None:
    """Từ chữ thường lạ được đếm sau NFC; chữ NFD đúng chính tả không bị tính là lạ."""
    vocab = frozenset({"bị", "cáo", "và", "tòa", "án"})
    text = ("bị cáo và tòa án " * 60) + "bị " * 10  # "bị" dạng NFD
    assert unknown_rate(text, vocab) == 0.0
    assert unknown_rate(text + "xyzz " * 30, vocab) > 4


def test_doc_defect_flags_broken_national_title() -> None:
    """Quốc hiệu rơi chữ ("CHỦ N VIỆT NAM", "VỆT NAM") làm cả bài bị coi là hỏng; quốc hiệu đúng (kể cả ngắt dòng) thì không."""
    assert doc_defect(["CỘNG HÒA XÃ HỘI CHỦ N VIỆT NAM\nBản án."]) == "defect_doc"
    assert doc_defect(["NƯỚC CỘNG HÒA XÃ HỘI CHỦ NGHĨA VỆT NAM\nBản án."]) == "defect_doc"
    assert doc_defect(["CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT\nNAM\nBản án."]) is None
    assert doc_defect(["CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nĐộc lập - Tự do - Hạnh phúc"]) is None


def test_letter_lists_in_legal_citations_are_not_lone_consonants() -> None:
    """Chữ cái điểm sau từ nối ("điểm a và g khoản 1", "các điểm b, e và s khoản 1") không bị tính là rơi chữ; "và b cáo" (rơi nguyên âm của "bị") vẫn tính."""
    legal = "Áp dụng các điểm b, e và s khoản 1 Điều 51; điểm a và g khoản 1 Điều 52; các điểm a, b và c khoản này."
    assert lone_consonant_count(legal) == 0
    assert doc_defect([legal + " " + legal]) is None
    assert lone_consonant_count("hồ sơ và b cáo kháng cáo") == 1
