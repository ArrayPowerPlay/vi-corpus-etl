"""Test làm sạch tiêu chuẩn TCVN / QCVN (vi_corpus/tcvn/clean.py): khung web, chấm lửng, mục lục, chữ tách, ghép dòng; không cần mạng."""

from pathlib import Path

import pytest

from vi_corpus.common.garbled import load_vocab
from vi_corpus.tcvn.clean import clean_tcvn, cut_furniture, is_syllable, join_split_letters

VOCAB_PATH = Path(__file__).resolve().parents[1] / "data" / "processed" / "ocr_bakeoff" / "syllables.json"
VOCAB = frozenset("với có tiêu chuẩn phương pháp chất của thể sử dụng bằng là không thử nghiệm đo a b c".split())


def test_cut_furniture_cuts_from_first_marker():
    """Khung web đầu tiên và mọi thứ sau nó bị cắt; văn bản không có khung giữ nguyên."""
    text = "Thân bài một.\nBạn Chưa Đăng Nhập Thành Viên! Vì chưa Đăng Nhập\nbản sao thân bài"
    out, cut = cut_furniture(text)
    assert out == "Thân bài một.\n" and cut > 0
    assert cut_furniture("Chỉ có thân bài.") == ("Chỉ có thân bài.", 0)


def test_login_sentences_and_phone_removed():
    """Câu mời đăng nhập và số điện thoại của trang bị xoá, chữ thân bài còn lại."""
    raw = ("Mỡ lợn là mỡ động vật dùng làm thực phẩm.\n...\n... ... ...\nHãy đăng nhập hoặc đăng ký Thành viên Pro tại đây để xem toàn bộ văn bản tiếng Anh.\n"
           "Bạn phải đăng nhập hoặc đăng ký Thành Viên TVPL Pro để sử dụng được đầy đủ các tiện ích. Mọi chi tiết xin liên hệ: ĐT: (028) 3930 3279 DĐ: 0906 22 99 66\n"
           "Phương pháp thử như sau.")
    out, stats = clean_tcvn(raw, VOCAB)
    assert "đăng nhập" not in out and "3930" not in out and "TVPL" not in out
    assert "..." not in out
    assert "Mỡ lợn là mỡ động vật" in out and "Phương pháp thử như sau." in out
    assert stats["login_removed"] >= 2


def test_toc_removed_but_body_kept():
    """Mục lục (có chấm dẫn hoặc không) bị bỏ, thân bài sau nó giữ."""
    raw = "MỤC LỤC\n1. Phạm vi ........ 5\n2. Định nghĩa\nPhụ lục A\nThiết bị này dùng để đo độ ẩm của mẫu thử nghiệm trong phòng thí nghiệm."
    out, _ = clean_tcvn(raw, VOCAB)
    assert "MỤC LỤC" not in out and "Phạm vi" not in out
    assert out.startswith("Thiết bị này dùng để đo")


def test_leader_in_form_keeps_text():
    """Chỗ điền của biểu mẫu ("Họ tên: .........") giữ phần chữ, chỉ thay chấm dẫn."""
    out, _ = clean_tcvn("Tên cơ sở kiểm tra: ................ ngày thử nghiệm", VOCAB)
    assert "Tên cơ sở kiểm tra" in out and "......" not in out


def test_join_split_letters():
    """Âm tiết bị tách ghép lại; hai từ thật, đơn vị "o C" và từ dính không bị ghép."""
    assert join_split_letters("tiêu ch uẩn v ớ i", VOCAB)[0] == "tiêu chuẩn với"
    assert join_split_letters("Ph ươ ng pháp", VOCAB)[0] == "Phương pháp"
    assert join_split_letters("của thể", VOCAB)[1] == 0  # hai âm tiết thật
    assert join_split_letters("ở 20 o C", VOCAB)[1] == 0
    assert join_split_letters("có th ể", VOCAB)[0] == "có thể" or "thể" not in VOCAB


@pytest.mark.parametrize("word,ok", [("với", True), ("nghiêng", True), ("cóthể", False), ("sửdụng", False), ("giant", False)])
def test_is_syllable(word, ok):
    """Cấu trúc âm tiết chặn ghép dính hai từ."""
    assert is_syllable(word) is ok


def test_reflow_keeps_headings_and_cells():
    """Dòng ngắt cứng ghép thành đoạn; đề mục đánh số, danh sách và ô số liệu đứng riêng."""
    raw = "1. Phạm vi áp dụng\nTiêu chuẩn này áp dụng cho mỡ\nđộng vật dùng làm thực phẩm.\n- mục thứ nhất;\n- mục thứ hai.\n0,05\n1,5"
    out, _ = clean_tcvn(raw, VOCAB)
    paras = out.split("\n\n")
    assert "Tiêu chuẩn này áp dụng cho mỡ động vật dùng làm thực phẩm." in paras[0]
    assert "- mục thứ nhất;" in paras and "0,05\n1,5" in paras  # ô bảng liền nhau một khối, không dòng trống


def test_table_cells_block_is_recognised_and_numbers_survive_prepare():
    """A2: dải ô bảng nối bằng "\n" để has_code_or_table nhận ra, nên bước prepare không xoá dòng số trơn "5", "7"."""
    from vi_corpus.pipeline.lines import has_code_or_table
    raw = "Bảng 1 - Khe hở\nKhe hở không khí\n3,5\n5\n4,5\n7\n8\n10\n12\nTiêu chuẩn này áp dụng cho mọi thiết bị điện dùng trong nhà."
    out, _ = clean_tcvn(raw, VOCAB)
    assert has_code_or_table(out)
    assert "5\n4,5\n7\n8" in out


def test_eth_capital_mapped_to_d_and_garbled_doc_dropped():
    """A3: "Ð" (font cũ thay cho "Đ") đổi thành "Đ"; văn bản đầy "ð" (font hỏng) vẫn bị bỏ."""
    out, _ = clean_tcvn("Ðiều 1. Tiêu chuẩn này áp dụng cho QÐ và TCÐ trong thử nghiệm.", VOCAB)
    assert out.startswith("Điều 1") and "Ð" not in out
    out, stats = clean_tcvn("ð ýờ ng " * 40, VOCAB)
    assert out == "" and stats.get("eth_garbled")


def test_ids_file_filter_uses_bare_ids():
    """A4: read_ids_file trả mã trần; bộ lọc `ids` so với `str(id)` của dòng."""
    import inspect
    from vi_corpus.tcvn import records
    assert 'str(row["id"]) not in ids' in inspect.getsource(records.iter_records)


@pytest.mark.skipif(not VOCAB_PATH.is_file(), reason="chưa có syllables.json")
def test_real_vocab_does_not_glue_words():
    """Với tập âm tiết thật, câu bình thường không bị ghép dính."""
    line = "Các thiết bị có thể sử dụng với dung môi"
    assert join_split_letters(line, load_vocab(VOCAB_PATH))[0] == line


def test_join_prefers_fewest_strays():
    """Quy hoạch động: "đ ộ t í nh" ra "độ tính" (không phải "đột í nh"); "độ c ần" ra "độ cần"."""
    vocab = VOCAB | {"độ", "đột", "tính", "cần", "độc", "ần"}
    assert join_split_letters("nồng đ ộ t í nh toán", vocab)[0] == "nồng độ tính toán"
    assert join_split_letters("nồng độ c ần thiết", vocab)[0] == "nồng độ cần thiết"


def test_soft_hyphen_removed_before_joining():
    """Dấu gạch nối mềm U+00AD chen giữa mảnh ("ch \xadư a") không cản việc ghép chữ tách."""
    out, _ = clean_tcvn("mà ch \xadư a có thể dùng", VOCAB | {"chưa", "ư"})
    assert "chưa" in out


def test_ident_separates_parts_but_merges_same_standard():
    """A1: định danh từ tiêu đề tách các phần của cùng bộ (14160-1 cam / 14160-2 bưởi) nhưng giữ cùng tiêu chuẩn cùng năm."""
    from vi_corpus.pipeline.dedup import doc_ident, ident_threshold
    from vi_corpus.tcvn.records import tcvn_ident
    cam, buoi = tcvn_ident("TCVN 14160 1 2024 Giong cay Phan 1 Giong cam"), tcvn_ident("TCVN 14160 2 2024 Giong cay Phan 2 Giong buoi")
    assert cam != buoi and ident_threshold(cam, buoi, 0.8, (0.7, 0.85, 0.99)) == 0.99
    assert ident_threshold(tcvn_ident("TCVN 6067 2018 Xi mang"), tcvn_ident("TCVN 6067 2018 Xi mang ben sulfat"), 0.8, (0.7, 0.85, 0.99)) == 0.7
    assert tcvn_ident("khong co so hieu") == "" and doc_ident({"ident_override": cam}) == cam
