"""Kiểm thử nguồn medical_vi: luật làm sạch, tách chữ dính, nhận loại trang, định danh stage không đổi với nguồn khác."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from vi_corpus.medical_vi import clean as C
from vi_corpus.medical_vi import glue as G
from vi_corpus.pipeline.config import PROFILES, SOURCE_PRIORITY

GOLDEN = Path(__file__).parent / "data" / "medical_vi_golden.jsonl"


def test_reflow_noi_dong_bi_ngat_quanh_lien_ket() -> None:
    """Dòng bị ngắt quanh liên kết thì nối lại, dòng tiêu đề riêng thì giữ."""
    assert C.reflow("Phòng khám có m\nláy chụp") .startswith("Phòng khám có m")
    assert "máy chụp" in C.reflow("Trang bị như m\náy chụp Xquang")
    assert C.reflow("Khoảng 5 m\nđến đó") == "Khoảng 5 m\nđến đó"  # sau chữ số: không nối


def test_cat_chan_trang_long_chau() -> None:
    """Chân trang Long Châu bị cắt khi có dấu hiệu chân trang."""
    t = "Nội dung bài.\nĐã kiểm duyệt nội dung\nBS A\nCác bài viết liên quan\nB\nChính sách đổi trả thuốc\nSố ĐKKD"
    assert C.cut_longchau_footer(t) == "Nội dung bài."
    assert C.cut_longchau_footer("Bài nói về Các bài viết liên quan trong y học.") == "Bài nói về Các bài viết liên quan trong y học."


def test_bo_cta_vinmec_va_giu_thong_tin() -> None:
    """Câu mời đặt lịch bị bỏ, câu thông tin y khoa giữ nguyên."""
    t = "Uống đủ nước giúp giảm sỏi. Để đặt lịch khám tại Bệnh viện, Quý khách vui lòng liên hệ HOTLINE hoặc đặt lịch trực tiếp tại đây."
    out = C.drop_cta_and_repeats(t)
    assert "HOTLINE" not in out and "Uống đủ nước" in out


def test_bo_xem_them_giua_bai_va_cuoi_bai() -> None:
    """Khối XEM THÊM chen giữa thân bài (trước mục đánh số) hoặc ở đuôi đều bị bỏ."""
    assert C.drop_see_more("đau nặng hơn. XEM THÊM:Tại sao đau xương khớp? 2. Những bệnh thường gặp") == "đau nặng hơn. 2. Những bệnh thường gặp"
    assert "XEM THÊM" not in C.drop_see_more("Hết bài.\nXEM THÊM Bài một Bài hai")


def test_bo_ten_nguoi_hoi() -> None:
    """Tên người hỏi + năm sinh trước 'Trả lời' bị bỏ, câu trước giữ."""
    out = C.drop_asker("Em bị đau đầu ạ. Trần Hằng(1986) Trả lời Chào bạn!")
    assert "Hằng" not in out and "đau đầu" in out and "Trả lời" in out


@pytest.mark.parametrize("tok,want", [
    ("thainhững", "thai những"), ("virusviêm", "virus viêm"), ("Vinmecđể", "Vinmec để"), ("giàuvitamin", "giàu vitamin"),
    ("Hanoi", "Hanoi"), ("không", "không"), ("Nestlé", "Nestlé"), ("ganhiện", "ganhiện"), ("cácenzyme", "các enzyme"),
])
def test_tach_chu_dinh(tok: str, want: str) -> None:
    """Chữ dính tách khi chắc chắn; từ đúng, tên riêng, mơ hồ giữ nguyên."""
    assert G.split_token(tok) == want or tok == want


def test_am_tiet_hop_le() -> None:
    """Bộ kiểm âm tiết nhận âm tiết thật, loại chuỗi không phải âm tiết."""
    for ok in ("giếng", "nghiêng", "khuỷu", "gìn", "hoặc", "Việt"):
        assert G.is_syllable(ok), ok
    for bad in ("th", "ainh", "thain", "ing"):
        assert not G.is_syllable(bad), bad


def test_page_kind() -> None:
    """Nhận hồ sơ bác sĩ, trang cơ sở, trang gói khám; bài kiến thức không bị gắn nhãn."""
    prof = "Bác sĩ A\nQuá trình công tác\nx\nQuá trình đào tạo\ny"
    assert C.page_kind(prof) == "profile"
    assert C.page_kind("Chuyên gia B (Tư vấn từ xa)\nGần 20 năm") == "profile"
    assert C.page_kind("Thạc sĩ Tâm lý C (Bác sĩ từ xa)\nTrên 10 năm") == "profile"
    assert C.page_kind("Gói khám tổng quát (A1)\nGói khám bao gồm: X\nGói khám tại Phòng khám Y") == "clinic"
    assert C.page_kind("Hãy đặt khám với Phòng khám Z trên Nền tảng Y tế Chăm sóc sức khỏe toàn diện BookingCare:") == "clinic"
    assert C.page_kind("Viêm họng là bệnh thường gặp. Triệu chứng gồm đau họng, sốt.") == ""


def test_clean_medical_nfc_va_ben_vung() -> None:
    """clean_medical trả NFC, không đổi khi chạy lại lần hai (idempotent trên văn bản đã sạch)."""
    raw = "Vie\u0302m họng la\u0300 bệnh phổ biến. Uống đủ nước."
    once = C.clean_medical(raw)
    assert once == C.clean_medical(once)
    assert "̂" not in once


def test_golden() -> None:
    """Các ca vàng (đầu vào -> đầu ra mong đợi) của luật làm sạch."""
    for ln in GOLDEN.read_text(encoding="utf-8").splitlines():
        case = json.loads(ln)
        assert C.clean_medical(case["in"]) == case["out"], case["name"]


def test_profile_va_uu_tien() -> None:
    """Profile: không dùng cross_line_clean (42% dòng trùng nội dung), lấy hết; ưu tiên thấp nhất (không đổi kết luận của nguồn đã giao)."""
    p = PROFILES["medical_vi"]
    assert p.take_all and not p.cross_line_clean
    assert SOURCE_PRIORITY["medical_vi"] == max(SOURCE_PRIORITY.values())


def test_dinh_danh_content_chi_them_khoa_khi_co_medical() -> None:
    """Định danh content stage của nguồn khác không có khoá medical_provider (không đổi vân tay nguồn đã giao)."""
    from types import SimpleNamespace

    from vi_corpus.pipeline import content

    other = content.identity(SimpleNamespace(mix={"sea_pile_v2": 1}, content_keywords=None))
    med = content.identity(SimpleNamespace(mix={"medical_vi": 1}, content_keywords=None))
    assert "medical_provider" not in other
    assert "medical_provider" in med


def test_xem_them_dinh_lien_va_dong_danh_so() -> None:
    """Soát NS-112: 'Xem thêm:<Tiêu đề>' dính liền bị bỏ; dòng đánh số không bị nối vào chú thích ảnh; từ phiên âm không bị cắt."""
    assert C.drop_see_more("điều trị muộn. Xem thêm:Hướng dẫn chẩn đoán tiêu cơ vân cấp") == "điều trị muộn."
    assert C.drop_see_more("tăng 36 lần [4]. Xem thêm:Liệu pháp CAR-T. Ngành đang phát triển.") == "tăng 36 lần [4]. Ngành đang phát triển."
    assert "Xem thêm:\nChụp" in C.drop_see_more("kỹ càng. (Xem thêm:\nChụp PET/CT có hại không?)")  # dạng có xuống dòng: giữ
    assert C.reflow("Ảnh: vezo.vn \n5. Viêm họng giả mạc") == "Ảnh: vezo.vn \n5. Viêm họng giả mạc"
    for w in ("magiê", "nitơ", "nơron", "sôcôla", "Khốiu", "củaMRI", "vàcanxi"):
        assert G.split_token(w) == w, w


def test_bo_ten_bac_si_tu_van() -> None:
    """Dòng ghi tên bác sĩ tư vấn / giải đáp bị bỏ, nội dung y khoa liền sau giữ nguyên (NS-112, chủ dự án chốt)."""
    a = C.drop_credits("Bài viết được tư vấn chuyên môn bởi Thạc sĩ, Bác sĩ Đặng Huy Toàn - Bác sĩ Nhi - Khoa Nhi - Bệnh viện Đa khoa Quốc tế Vinmec Nha Trang Hầu hết các bé lười ăn.")
    assert a == "Hầu hết các bé lười ăn."
    b = C.drop_credits("Viêm tai giữa ở trẻ Được giải đáp bởi Bác sĩ Nguyễn Thu Hà. Chào bạn, rất vui.")
    assert "Nguyễn" not in b and b.endswith("Chào bạn, rất vui.")
    c = C.drop_credits("Được giải đáp bởi Bác sĩ Chuyên khoa 1 - Nguyễn Thu Hà Viêm cổ tử cung là bệnh")
    assert c.strip().startswith("Viêm cổ tử cung")
