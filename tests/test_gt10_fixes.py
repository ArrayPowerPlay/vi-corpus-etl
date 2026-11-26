"""
Kiểm sửa GT-10: đổi "ñ" đầu từ thành "đ" trong văn bản tiếng Việt (font VNI ánh xạ đ sang ñ), ở vi_corpus.pipeline.normalize.
Câu ví dụ lấy từ chunk thật của giáo trình ("Nồng ñộ hạt dẫn"). Không cần mạng, GPU hay mô hình.
"""

from vi_corpus.pipeline.normalize import NORMALIZER_VERSION, fix_n_tilde, normalize_rows, normalize_text

VI = ("Chất bán dẫn có những tính chất cơ bản được trình bày trong chương này, bao gồm cả hạt dẫn và các mức năng lượng "
      "của điện tử trong mạng tinh thể. ")


def test_doi_n_tilde_dau_tu_trong_van_ban_viet():
    """ñ / Ñ đầu từ kế sau nguyên âm, trong văn bản tiếng Việt -> đ / Đ; kể cả chữ hoa và nguyên âm có dấu."""
    text, n = fix_n_tilde(VI + "Nồng ñộ hạt dẫn; ñược ñiều khiển; ÑƯỢC; Ñiện áp.")
    assert text == VI + "Nồng độ hạt dẫn; được điều khiển; ĐƯỢC; Điện áp." and n == 5


def test_giu_ten_rieng_va_van_ban_khong_phai_tieng_viet():
    """ñ giữa từ (Peña, señor) giữ nguyên dù văn bản là tiếng Việt; văn bản tiếng Anh / Tây Ban Nha không bị đổi."""
    text, n = fix_n_tilde(VI + "Tác giả Peña và señor Núñez ở España.")
    assert text == VI + "Tác giả Peña và señor Núñez ở España." and n == 0
    english = "The señor said ñandú is a bird; ñu and ñoño are words. " * 5
    assert fix_n_tilde(english) == (english, 0)
    assert fix_n_tilde("Ñu ñu ñoño đạt") == ("Ñu ñu ñoño đạt", 0)  # quá ít chữ tiếng Việt: không đủ bằng chứng


def test_n_tilde_truoc_phu_am_va_khong_co_n_tilde():
    """ñ đầu từ nhưng kế sau là phụ âm / dấu câu giữ nguyên (không phải âm tiết tiếng Việt); không có ñ thì trả về ngay."""
    text, n = fix_n_tilde(VI + "ñrt ñ. ñ")
    assert text == VI + "ñrt ñ. ñ" and n == 0
    assert fix_n_tilde(VI) == (VI, 0)


def test_normalize_text_va_rows_dem_n_tilde():
    """normalize_text đổi ñ; normalize_rows ghi n_tilde_fixed và phiên bản 5 (bản 4 trở xuống phải chạy lại stage prepare)."""
    assert normalize_text(VI + "Nồng ñộ hạt dẫn") == VI.strip() + " Nồng độ hạt dẫn"
    rows, st = normalize_rows([{"text": VI + "ñược ñó"}, {"text": "The señor"}])
    assert rows[0]["text"].endswith("được đó") and rows[1]["text"] == "The señor"
    assert st["n_tilde_fixed"] == 2 and st["normalizer_version"] == NORMALIZER_VERSION == "5"
