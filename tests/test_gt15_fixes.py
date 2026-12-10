"""
Kiểm GT-15: hai tín hiệu mới của bộ dò chữ hỏng (vi_corpus.common.garbled: "oov" từ có dấu ngoài tập âm tiết, "oddchar" ký tự lạ), ngưỡng giáo trình,
và bản đếm trước số trang OCR thêm từ checkpoint (vi_corpus.giao_trinh.plan_extra_ocr). Câu mẫu lấy từ trang thật của giáo trình. Không cần mạng, GPU.
"""

from vi_corpus.common.garbled import (DEFAULT_THRESHOLDS, REASON_DOC, REASON_PAGE, odd_char_counts, page_measures, page_signals, signals_from_measures,
                                      vi_oov_rate)
from vi_corpus.giao_trinh.extract import EXTRACT_VERSION, GIAO_TRINH_THRESHOLDS, GIAO_TRINH_THRESHOLDS_G3
from vi_corpus.giao_trinh.plan_extra_ocr import page_layer, plan_checkpoint

GOOD = ("Nền kinh tế thế giới: tổng thể các nền kinh tế của các quốc gia trên thế giới có mối liên hệ và tác động qua lại lẫn nhau thông qua "
        "sự phân công lao động quốc tế cùng với các quan hệ kinh tế. ") * 2
BAD = ("Nền kinh tế thế giới: tổng thể cỏc nền kinh tế của cỏc quốc gia trờn thế giới cú mối liờn hệ và tỏc động qua lại lẫn nhau thụng qua "
       "sự phõn cụng lao động quốc tế cựng với cỏc quan hệ kinh tế. ") * 2
VOCAB = frozenset(w.strip(".:,").lower() for w in GOOD.split())  # tập âm tiết mẫu: mọi từ của câu đúng


def test_oov_bat_chu_sai_dau_kieu_windows1258():
    """Trang 'cỏc trờn liờn' (họ Windows-1258) có tỷ lệ từ có dấu ngoài từ điển cao; trang đúng là 0."""
    assert vi_oov_rate(GOOD, VOCAB)[0] == 0.0
    rate, n = vi_oov_rate(BAD, VOCAB)
    assert n >= 30 and rate >= 0.15


def test_oov_bo_qua_ascii_viet_tat_d_va_trang_khong_phai_tieng_viet():
    """Từ ASCII (mã nguồn, tiếng Anh) và từ chỉ có 'đ' ngoài ASCII (Uđm, ĐKTĐ) không bị đếm; ƣ / ñ đã sửa tất định không bị đếm; trang tiếng Anh trả (0, 0)."""
    text = GOOD + " calloc sockaddr_in pointer Uđm Sđm ĐKTĐ phƣơng ñược"
    assert vi_oov_rate(text, VOCAB | {"phương", "được"})[0] == 0.0
    english = "The Föllinger and Prozeßautomatisierung references in the bibliography are German titles. " * 5
    assert vi_oov_rate(english, VOCAB) == (0.0, 0)


def test_oddchar_dem_pua_rac_font_toan_va_fffd_khong_dem_font_symbol():
    """PUA của font Symbol (U+F0B1 '±') đổi được nên không đếm; PUA khác, chữ Ấn Độ (rác font toán), U+FFFD, ký tự chưa gán mã (U+0378) được đếm theo từng loại."""
    assert odd_char_counts("a\uf0b1b")[1] == 0
    top, pua, junk, unassigned, fffd = odd_char_counts("x" + "\uf8f4" * 6 + "\u0915\u0916\u0917" + "\ufffd" * 2 + "\u0378")
    assert (pua, junk, fffd, unassigned) == (6, 3, 2, 1) and top == 6


def test_tin_hieu_moi_tat_o_nguong_mac_dinh_bat_o_giao_trinh():
    """VJOL / VISTA (ngưỡng mặc định) không có oov / oddchar; giáo trình bật cả hai; ngưỡng G3 giữ hành vi cũ."""
    formula = GOOD + "\uf8f4" * 6
    for text, sig in ((BAD, "oov"), (formula, "oddchar")):
        assert sig not in page_signals(text, DEFAULT_THRESHOLDS, VOCAB)
        assert sig not in page_signals(text, GIAO_TRINH_THRESHOLDS_G3, VOCAB)
        assert sig in page_signals(text, GIAO_TRINH_THRESHOLDS, VOCAB)
    assert page_signals(GOOD, GIAO_TRINH_THRESHOLDS, VOCAB) == []
    assert EXTRACT_VERSION == "g4"
    m = page_measures(GOOD, None)
    assert m["oov"] is None and "oov" not in signals_from_measures(m, GIAO_TRINH_THRESHOLDS)


def test_plan_checkpoint_dung_lai_lop_chu_va_dem_trang_them():
    """Checkpoint g3 dựng lại đúng lý do cũ (mismatch 0); trang text hỏng kiểu mới thành trang OCR thêm, trang đã OCR không bị đếm."""
    ck = {"pages": [
        {"method": "text", "text": GOOD},
        {"method": "text", "text": BAD},
        {"method": "ocr_vlm", "text": "đã OCR", "reason": REASON_PAGE, "garbled_text": "Baỷng hieọu ủoọ ngửụứi " * 10},
        {"method": "ocr_vlm", "text": "trang scan"},
        {"method": "empty", "text": ""},
        {"method": "text", "text": GOOD},
        *[{"method": "text", "text": GOOD} for _ in range(4)],  # đủ trang đúng để 2 / 8 trang bị nghi chưa tới ngưỡng OCR cả bài (30%)
    ]}
    assert page_layer(ck["pages"][3]) is None and page_layer(ck["pages"][2]).startswith("Baỷng")
    out = plan_checkpoint(ck, VOCAB, None)
    assert out["mismatch"] == 0 and out["layer_pages"] == 8
    assert [(e["page"], e["reason"]) for e in out["extra"]] == [(1, REASON_PAGE)]
    assert "oov" in out["extra"][0]["signals"]


def test_plan_checkpoint_day_ca_tai_lieu_khi_du_trang_bi_nghi():
    """>= 30% trang chữ bị nghi thì các trang chữ còn lại thành garbled_doc (OCR cả bài)."""
    ck = {"pages": [{"method": "text", "text": BAD}, {"method": "text", "text": GOOD}, {"method": "text", "text": GOOD}]}
    out = plan_checkpoint(ck, VOCAB, None)
    assert [(e["page"], e["reason"]) for e in out["extra"]] == [(0, REASON_PAGE), (1, REASON_DOC), (2, REASON_DOC)]
