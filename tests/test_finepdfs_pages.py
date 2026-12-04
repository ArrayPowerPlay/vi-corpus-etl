"""
Test chẻ trang và làm sạch theo trang của FinePDFs (vi_corpus/finepdfs/pages.py), không cần mạng.
"""

from vi_corpus.finepdfs.pages import clean_doc, page_bounds, split_pages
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
