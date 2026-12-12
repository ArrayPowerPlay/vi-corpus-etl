"""
Test chẻ trang và làm sạch theo trang của FinePDFs (vi_corpus/finepdfs/pages.py), không cần mạng.
"""

from vi_corpus.finepdfs.pages import clean_doc, page_bounds, split_pages, fix_fused
from vi_corpus.finepdfs.layout import normalize_id


def test_normalize_id_handles_urn_forms():
    """Id dạng <urn:uuid:...> và dạng trần cùng một khoá; chữ hoa thành chữ thường."""
    assert normalize_id("<urn:uuid:ABC-123>") == "abc-123"
    assert normalize_id("abc-123") == "abc-123"
    assert normalize_id(None) == ""


def test_split_pages_is_lossless_for_any_page_ends():
    """Ghép các trang lại luôn ra đúng văn bản gốc, kể cả page_ends lệch, vượt độ dài, giảm, hoặc rỗng."""
    text = "Dòng một\nDòng hai\n\nĐoạn ba dài hơn một chút\nDòng bốn\n" * 5
    for ends in ([], None, [10], [10, 40, len(text)], [5, 3, 999999], [0, 0, 20], [len(text) + 65], [len(text) - 209]):
        assert "".join(split_pages(text, ends)) == text, ends


def test_page_bounds_snap_to_line_start_and_last_page_reaches_end():
    """Ranh giới được đẩy về đầu dòng gần nhất; trang cuối kéo tới hết văn bản dù page_ends[-1] ngắn hơn."""
    text = "aaaa\nbbbb\ncccc\ndddd\n"
    b = page_bounds(text, [7, 12])  # 7 nằm giữa "bbbb" -> đẩy về 5 hoặc 10 (gần nhất)
    assert b[0][0] == 0 and b[-1][1] == len(text)
    assert all(x[1] == y[0] for x, y in zip(b, b[1:]))
    assert text[b[0][1] - 1] == "\n"


def test_clean_doc_drops_foreign_language_and_empty_pages():
    """Trang sai ngôn ngữ (san_Latn) và trang không có chữ bị bỏ; 'unknown' và tiếng Anh được giữ; chỗ bỏ được nối bằng dòng trống."""
    pages = ["Trang một tiếng Việt\n", "gibberish gibberish\n", "12 34\n", "Page four english\n", "Trang năm\n"]
    text = "".join(pages)
    ends, pos = [], 0
    for p in pages:
        pos += len(p)
        ends.append(pos)
    out, st = clean_doc(text, ends, ["vie_Latn", "san_Latn", "unknown", "eng_Latn", "vie_Latn"])
    assert "gibberish" not in out and "12 34" not in out
    assert "Trang một" in out and "Page four" in out and "Trang năm" in out
    assert st.pages == 5 and st.dropped_lang == 1 and st.dropped_empty == 1
    assert "Trang một tiếng Việt\n\nPage four english\nTrang năm" == out  # chỗ có trang bị bỏ -> dòng trống; hai trang liền nhau nối nguyên


def test_clean_doc_removes_running_headers_and_page_numbers_but_keeps_structure():
    """Tiêu đề chạy lặp ở mép >= 3 trang và số trang bị bỏ; dòng trống, bảng markdown, dòng ngắn trong thân trang còn nguyên."""
    mid = ["Alpha", "Beta", "Gamma", "Delta"]
    pages = [f"TẠP CHÍ KHOA HỌC\n{mid[i - 1]}\nNội dung trang {i}\n\n| a | b |\n| 1 | 2 |\n\nDòng cuối trang {i}\nHết {mid[i - 1]}\n{i}\n" for i in range(1, 5)]
    text = "".join(pages)
    ends, pos = [], 0
    for p in pages:
        pos += len(p)
        ends.append(pos)
    out, st = clean_doc(text, ends, ["vie_Latn"] * 4)
    assert "TẠP CHÍ KHOA HỌC" not in out
    assert st.lines_removed >= 4 + 4  # 4 tiêu đề + 4 số trang
    assert "| a | b |" in out and "\n\n" in out  # bảng và dòng trống còn
    assert out.count("Nội dung trang") == 4 and out.count("Dòng cuối trang") == 4


def test_clean_doc_keeps_numbered_structure_lines_at_page_edges():
    """Dòng đánh số có cấu trúc ('Câu 1.', 'Bài 2:') ở đầu mỗi trang là nội dung (đề thi), không bị coi là tiêu đề chạy."""
    pages = [f"Câu {i}. Tính giá trị biểu thức số {i}\nLời giải chi tiết cho bài {i}\nKết quả {i * 3}\nBài {i}: {i * 2}\n" for i in range(1, 6)]
    text = "".join(pages)
    ends, pos = [], 0
    for p in pages:
        pos += len(p)
        ends.append(pos)
    out, _ = clean_doc(text, ends, ["vie_Latn"] * 5)
    assert all(f"Câu {i}. Tính" in out and f"Bài {i}:" in out for i in range(1, 6))


def test_clean_doc_keeps_everything_when_fewer_than_three_pages():
    """Dưới 3 trang không đủ bằng chứng tiêu đề chạy: không bỏ dòng chữ nào (chỉ số trang đơn lẻ ở mép có thể bị bỏ)."""
    text = "TIÊU ĐỀ\nNội dung\n"
    out, st = clean_doc(text, [len(text)], ["vie_Latn"])
    assert out == "TIÊU ĐỀ\nNội dung" and st.lines_removed == 0


def test_clean_doc_language_length_mismatch_skips_language_filter():
    """Số ngôn ngữ lệch số trang thì không lọc theo ngôn ngữ (không đoán)."""
    text = "Trang một\nTrang hai\n"
    out, st = clean_doc(text, [10, len(text)], ["san_Latn"])
    assert st.dropped_lang == 0 and "Trang một" in out


def test_fp_a_vni_va_enye():
    """FP-A: trang font VNI bị bỏ, trang dùng ñ thay đ được sửa, tên riêng / Pali giữ nguyên."""
    from vi_corpus.finepdfs.pages import fix_enye, is_vni_page

    vni = "Nhö naøy, böôùc ñeàu vaø söï thöïc hieän cuûa ngöôøi hoï ñaõ toång theå " * 3
    assert is_vni_page(vni)
    assert not is_vni_page("Nhà vật lý Köhler đã viết một bài báo. " + "Bài báo rất dài về lý thuyết điện từ học và quang học hiện đại. " * 40)
    vi = "Các ñịnh nghĩa ñược nêu ở ñiều trước, người học cần nắm vững để vận dụng vào thực tế cuộc sống hằng ngày của họ ạ ậ ế ề ộ ợ ụ ứ ữ ự " * 2
    assert "đ" in fix_enye(vi) and "ñ" not in fix_enye(vi)
    pali = "Paṇḍitānañca sippañca Dānañca katapuññatā. " * 10
    assert fix_enye(pali) == pali


def test_tach_chu_dinh():
    """Chữ dính của docling được tách khi văn bản có nhiều kiểu dính; tên phiên âm và văn bản ít lỗi giữ nguyên."""
    base = ("Chúng ta về các nơi số người từ Hải để làm thiết bị tia được thể có cả và vào tập giả thì sẽ thấy vấn đề Giê "
            "chỉ đó mà rào cản nỗ lực quả hợp ")
    bad = "vềcác sốngười TừHải đểlàm bịtia thểđược cóthểđược vàtập giảthì nỗlực hiệuquả Giêsu Môsê hoàng khuỷu"
    out, n = fix_fused(base * 3 + bad)
    assert n >= 8
    for w in ("về các", "số người", "Từ Hải", "để làm", "bị tia", "thể được", "có thể được", "và tập", "giả thì", "nỗ lực"):
        assert w in out
    assert "Giêsu" in out and "Môsê" in out and "hoàng khuỷu" in out
    it = base * 50 + "vềcác Giêsu"
    assert fix_fused(it) == (it, 0)


def test_trang_vni_windows():
    """Trang gõ kiểu VNI-Windows bị nhận ra; một tên Pháp lặp lại và tiếng Việt thường thì không."""
    from vi_corpus.finepdfs.pages import is_vni_page

    assert is_vni_page("Noùi doái: Noùi chung laø nhöõng lôøi khoâng ñuùng söï thaät, chuyeân khoâng noùi coù " * 3)
    assert not is_vni_page("Jacques và Raïssa tham dự các giảng khóa của triết gia ở trường học lớn. " + "Triết lý đưa ra giải pháp thay thế cho chủ nghĩa duy vật. " * 30)
    assert not is_vni_page("Triết lý của Bergson đưa ra một giải pháp thay thế cho chủ nghĩa duy vật, hoa hoè loà xoà. " * 5)


def test_trang_tcvn3():
    """Trang TCVN3 được đổi sang Unicode; trang font VPS (đổi ra rác) bị bỏ; trang thường giữ nguyên."""
    from vi_corpus.finepdfs.pages import fix_tcvn3

    out = fix_tcvn3("C¨n bËc hai cña mét sè a kh«ng ©m lµ sè x sao cho x b»ng a. " * 3)
    assert "Căn bậc hai của một số" in out
    assert fix_tcvn3("ði«u lành và làm ðßþc ði«u lành s¨ ðßa lÕ i kªt quä t¯t ngß¶i " * 3) is None
    s = "Căn bậc hai của một số không âm."
    assert fix_tcvn3(s) == s


def test_clean_doc_drops_image_placeholder_lines():
    """Dòng chỉ chứa `![..](image)` bị bỏ; ảnh nằm trong ô bảng và câu văn thường giữ nguyên."""
    text = "Đoạn một có chữ.\n\n![Hình 4-10](image)\n\nĐoạn hai có chữ.\n\n| ![Map](image7.png) | b |\n"
    out, _ = clean_doc(text, None)
    assert "![Hình 4-10]" not in out
    assert "Đoạn một có chữ.\n\nĐoạn hai có chữ." in out
    assert "![Map](image7.png)" in out


def test_clean_doc_drops_image_placeholder_variants():
    """Các biến thể chỗ giữ ảnh: không có đích, đích `Image` / `image-url` / URL, nhiều ảnh một dòng, ngoặc vuông lồng."""
    for ph in ["![Hình vẽ]", "![Hình 1.6 [30]](image)", "![x](Image)", "![x](image-url)", "![a](image1.png) ![b](image2.png)",
               "![Hình 3](http://example.org/a)"]:
        out, _ = clean_doc(f"Trước đó có chữ.\n\n{ph}\n\nSau đó có chữ.\n", None)
        assert out == "Trước đó có chữ.\n\nSau đó có chữ.", ph
    out, _ = clean_doc("Có chữ ![ảnh](image) giữa dòng.\n", None)
    assert "![ảnh](image)" in out
