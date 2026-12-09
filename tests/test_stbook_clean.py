"""Test bộ làm sạch stbook (vi_corpus.stbook.clean) trên các trang dựng theo mẫu lỗi thật của OCR stbook."""

from vi_corpus.stbook.clean import (_drop_furniture, clean_book, drop_ref_list, note_chars_from_layout, page_kinds, split_by_rule, strip_note_refs,
                                    strip_page_noise, strip_stray_logo)

FILL = "Đây là một đoạn thân bài đủ dài để trang không bị coi là bìa, nói về công tác xây dựng Đảng và Nhà nước trong thời kỳ đổi mới. " * 4


def _book(pages: list[str], lead: int = 10) -> list[str]:
    """Chèn `lead` trang thân bài ở đầu để các trang cần thử nằm ngoài vùng bìa."""
    return [f"{FILL}\n\n{i + 1}" for i in range(lead)] + pages + [FILL, FILL, FILL]


def test_bo_cau_vlm_noi_ve_anh():
    """Câu tiếng Anh của VLM và đoạn suy luận cuối trang bị bỏ, chữ thật giữ nguyên."""
    assert strip_page_noise("There is no text on the page image.").strip() == ""
    page = "Nội dung thật.\n\n258\n\nNote: The table structure is preserved.\nFinal decision: Include both."
    assert strip_page_noise(page).split() == ["Nội", "dung", "thật.", "258"]


def test_noi_cau_vat_trang_va_bo_chu_thich_trich_dan():
    """Câu vắt hai trang được nối liền; chú thích trích dẫn (không có ảnh bố cục) bị bỏ cùng số đánh dấu; số trang, logo bị bỏ."""
    pages = _book([
        f"{FILL}\n\nVăn hóa thấm nhuần tinh thần dân tộc,¹\n\n1. Đảng Cộng sản Việt Nam: Văn kiện Đại hội XII, Sđd, tr.87.\n\n11\n\nST",
        "12\n\nnhân văn, dân chủ và khoa học.\n\nĐoạn kế tiếp mở đầu ở đây.",
    ])
    text = clean_book(pages)
    assert "dân tộc, nhân văn, dân chủ và khoa học." in text
    assert "Sđd" not in text and "Đoạn kế tiếp" in text
    assert "\nST" not in text and "\n12" not in text


def test_tieu_de_chay_bi_bo_dong_noi_dung_lap_duoc_giu():
    """Tiêu đề chạy viết hoa bị bỏ; dòng nội dung lặp ("Thưa các đồng chí,", "Tháng 9, ngày 5") được giữ."""
    pages = _book([f"{20 + i} HỒ CHÍ MINH TOÀN TẬP - TẬP 7\n\nTháng 9, ngày 5\n\nThưa các đồng chí,\n\n{FILL}" for i in range(6)])
    text = clean_book(pages)
    assert "HỒ CHÍ MINH TOÀN TẬP" not in text
    assert text.count("Thưa các đồng chí,") == 6
    assert text.count("Tháng 9, ngày 5") == 6


def test_bo_trang_ban_quyen_muc_luc_va_bang_tra_cuu():
    """Trang bản quyền, mục lục, bảng tra cứu tên tác phẩm bị bỏ cả trang; trang chú thích được giữ."""
    imprint = "Chịu trách nhiệm xuất bản\nGIÁM ĐỐC\nChịu trách nhiệm nội dung\nBiên tập nội dung: A\nTrình bày bìa: B\n" * 3
    toc = "MỤC LỤC\nLời Nhà xuất bản\n5\nChương I\n9\nChương II\n21\nChương III\n44"
    index = "\n\n".join(f"Ban-dắc. Tác phẩm số {i}. - {300 + i}." for i in range(8))
    notes = "CHÚ THÍCH\n\n" + "\n\n".join(f"{i} Xem C. Mác. \"Tư bản\", t. III, tr. 825. – 371." for i in range(8))
    kinds = page_kinds(_book([imprint, toc, index, notes]))
    assert kinds[10:14] == ["imprint", "toc", "index", "body"]


def test_dong_ngat_cung_duoc_noi_bang_va_danh_sach_giu_xuong_dong():
    """Dòng ngắt cứng của một câu được nối; mục danh sách và ô bảng giữ xuống dòng riêng."""
    wrapped = "Trong vấn đề tính đấu tranh của mâu thuẫn, gồm có vấn đề\nđối kháng và các vấn đề khác:\n- một là đấu tranh;\n- hai là thống nhất."
    table = "STT\nNhiệm vụ\nCơ quan\n6\nKhung chỉ số\nNgân sách"
    text = clean_book(_book([f"{wrapped}\n\n{table}\n\n{FILL}"]))
    assert "gồm có vấn đề đối kháng và các vấn đề khác:\n- một là đấu tranh;\n- hai là thống nhất." in text
    assert "STT\nNhiệm vụ\nCơ quan\n6\nKhung chỉ số\nNgân sách" in text


def test_muc_danh_sach_dai_khong_bi_coi_la_chu_thich():
    """Mục "(8) ..." nối tiếp "(7) ..." ở cuối trang là thân bài, không bị dời đi."""
    page = f"(7) Mục thứ bảy nói về công tác tuyên giáo.\n\n(8) Mục thứ tám: {FILL}"
    stats: dict = {}
    clean_book(_book([page]), stats)
    assert not stats.get("footnote_blocks")


def test_tieu_de_chay_hiem_va_bi_cat_khong_chen_vao_giua_cau():
    """Tiêu đề bị cắt "...", tiêu đề chữ thường kèm số trang, tiêu đề chỉ xuất hiện một lần: đều bị bỏ, câu vắt trang được nối."""
    pages = _book([
        f"{FILL}\n\nPhát huy dân chủ đi đôi với giữ vững nguyên tắc,",
        "148 VỮNG TIN VÀO SỰ LÃNH ĐẠO CỦA ĐẢNG...\n\nkỷ luật, kỷ cương của Đảng. Đạo luật đó đi theo đường lối",
        "LỜI NÓI ĐẦU\n\nphát triển tư bản chủ nghĩa.",
    ])
    text = clean_book(pages)
    assert "nguyên tắc, kỷ luật, kỷ cương của Đảng." in text
    assert "đường lối phát triển tư bản chủ nghĩa." in text
    assert "VỮNG TIN" not in text and "LỜI NÓI ĐẦU" not in text


def test_chu_thich_dai_khong_trich_dan_bi_bo_khi_cau_con_viet_tiep():
    """
    Không có ảnh bố cục: chú thích không trích dẫn nằm dưới câu dở (trang sau viết tiếp câu) bị bỏ khi thân bài có dấu tham chiếu và
    chú thích ngắn hơn CONTINUED_NOTES_MAX; mục đánh số dài của thân bài ("2.3.1. ...") không có dấu tham chiếu thì giữ.
    """
    note = "1. Chính sách mười điểm: " + "một là đoàn kết toàn dân để giành độc lập hoàn toàn cho đất nước. " * 7
    pages = _book([f"{FILL}\n\nChính quyền cách mạng¹ ở thành phố quyết định tịch thu\n\n{note}", "hàng hóa trong kho để cứu tế."])
    text = clean_book(pages)
    assert "tịch thu hàng hóa trong kho để cứu tế." in text
    assert "Chính sách mười điểm" not in text
    section = "2.3.1. Những kết quả chủ yếu\n\n" + "Tốc độ tăng trưởng của các thành phần kinh tế có chuyển biến tích cực. " * 12
    text = clean_book(_book([f"{FILL}\n\n2.3. Về phát triển các thành phần kinh tế; về phát triển kinh tế tập thể, hợp\n\n{section}",
                             "tác xã trong giai đoạn mới."]))
    assert "Những kết quả chủ yếu" in text


def test_bang_tra_cuu_moi_muc_mot_dong_va_trang_vlm_bia_bi_bo():
    """Bảng tra cứu không có dòng trống giữa các mục vẫn bị nhận; trang VLM bịa lời tiếng Việt bị bỏ cả trang."""
    index = "Mục lục vấn đề\n899\n\n" + "\n".join(f"– lý luận nhận thức số {i} – {300 + i} - {310 + i}." for i in range(10))
    assert page_kinds(_book([index]))[10] == "index"
    assert strip_page_noise("Điều này không thể thực hiện được vì hình ảnh bạn cung cấp không chứa văn bản.") == ""


def test_anh_markdown_the_html_day_cham_va_trang_lap_tu():
    """Ảnh markdown chỉ còn chú thích, thẻ sup bị gỡ, dãy chấm dẫn rút gọn, trang VLM lặp một từ bị bỏ."""
    page = f"![Ảnh lưu niệm](https://i.imgur.com/x.png)\n\nXếp thứ 14<sup>th</sup>.\n\nChâu Âu................... 224\n\n{FILL}"
    text = clean_book(_book([page, "Kinh tế " + "thị " * 20]))
    assert "Ảnh lưu niệm" in text and "imgur" not in text and "14th." in text
    assert "Châu Âu... 224" in text
    assert "thị thị" not in text


def test_chong_tieu_de_logo_nhieu_dong_bi_bo_loi_mo_bai_duoc_giu():
    """Logo kỷ niệm và tên sách nhiều dòng dính liền thân bài bị bỏ trên mọi trang; "Thưa các đồng chí," đầu trang được giữ."""
    head = "{n}\n10 - 9\n1945 - 2025\nHẢI QUAN VIỆT NAM\nXÂY DỰNG VÀ TRƯỞNG THÀNH (1945 - 2025)\n"
    pages = _book([head.format(n=11 + i) + f"Thưa các đồng chí,\n\n{FILL}" for i in range(12)])
    text = clean_book(pages)
    assert "HẢI QUAN" not in text and "10 - 9" not in text and "1945 - 2025" not in text
    assert text.count("Thưa các đồng chí,") == 12


def test_trang_dac_day_so_trang_la_bang_chi_dan_bang_so_lieu_thi_khong():
    """Mục lục vấn đề (mục dài kèm dãy "tập, trang") bị bỏ; bảng số liệu có số thập phân được giữ."""
    index = "\n".join(f"- lao động dưới chủ nghĩa tư bản - {i}, 780-782; 6, 541-543, 555-559; 16, 353, 402;" for i in range(10))
    table = "\n".join(f"Vùng {i} 7,6 41,9 33,5 29,6 31,4 31,8" for i in range(10))
    kinds = page_kinds(_book([index, table]))
    assert kinds[10:12] == ["index", "body"]


def test_trang_chup_ban_thao_bi_bo_trang_chu_co_but_tich_duoc_giu():
    """Trang chụp bản thảo (VLM bịa văn) bị bỏ cả trang; trang thư thật kèm dòng "Bút tích ..." được giữ."""
    fake = "Chính sách này là một bước tiến quan trọng.\n\nTrang 157 bản thảo của V. I. Lê-nin \"Hai sách lược\". - Năm 1905\n\nẢnh thu nhỏ"
    assert strip_page_noise(fake) == ""
    real = "Thân mến chúc ông sức khỏe.\n\nBút tích tiếng Anh, bản chụp lưu tại Viện Hồ Chí Minh."
    assert "Thân mến" in strip_page_noise(real)


def test_chong_tieu_de_viet_hoa_nhieu_khoi_truoc_nua_sau_cua_cau():
    """Nhiều khối tiêu đề viết hoa đứng trước phần viết tiếp của câu đều bị bỏ."""
    head = "PHƯƠNG HƯỚNG VÀ NHIỆM VỤ CỦA KẾ HOẠCH\n\n5 NĂM PHÁT TRIỂN VÀ CẢI TẠO KINH TẾ,\n\nCÁC NGÀNH KINH TẾ QUỐC DÂN\n\n"
    text = clean_book(_book([f"{FILL}\n\nPhải đẩy", head + "mạnh thủy lợi hóa trên từng vùng."]))
    assert "Phải đẩy mạnh thủy lợi hóa" in text and "KINH TẾ" not in text


def test_muc_danh_so_sau_tieu_de_khong_bi_coi_la_chu_thich():
    """Mục "1. ..." đứng sau tiêu đề viết hoa là thân bài dù câu cuối trang còn viết tiếp."""
    page = f"{FILL}\n\nII- KHAI THÁC, SỬ DỤNG VÀ NHU CẦU QUẢN LÝ ĐẠI DƯƠNG\n\n1. Sử dụng đa ngành\n\nTài nguyên biển rất phong"
    text = clean_book(_book([page, "phú, đa dạng về kiểu loại."]))
    assert "1. Sử dụng đa ngành" in text and "rất phong phú, đa dạng" in text


def test_muc_luc_khong_tieu_de_va_chi_muc_thu_bi_bo_bien_nien_duoc_giu():
    """Mục lục nhận theo số trang tăng dần; chỉ mục "– tập, trang." bị bỏ; biên niên kết thúc bằng ngày tháng được giữ."""
    toc = "\n".join(f"- Phát biểu tại hội nghị chuyên đề số {i} của Thành phố {3 + 3 * i}" for i in range(8))
    letters = "\n".join(f"Gửi đồng chí số {i}. Ngày 14 tháng Sáu 1921. – 52, {350 + i}." for i in range(12))
    diary = "\n".join(f"Ngày {i} tháng 9\nBộ Ngoại thương ra thông tư mới về hải quan." for i in range(4, 12))
    kinds = page_kinds(_book([toc, letters, diary]))
    assert kinds[10:13] == ["toc", "index", "body"]


def _layout(body_lines: int, note_lines: int, note_width: int = 600) -> dict:
    """Bố cục giả: số trang ở đầu, body_lines dòng thân bài rộng 600, gạch, note_lines dòng chú thích, số trang + logo ở cuối."""
    lines = [[60, 80, 100, 160]] + [[120 + 40 * k, 145 + 40 * k, 100, 700] for k in range(body_lines)]
    y = 120 + 40 * body_lines + 20
    lines += [[y + 20 + 30 * k, y + 40 + 30 * k, 100, 100 + note_width] for k in range(note_lines)]
    lines.append([1340, 1380, 100, 700])
    return {"w": 800, "rule": [y, 100, 250], "lines": lines}


def test_uoc_so_ky_tu_chu_thich_tu_anh_bo_dong_mep_trang():
    """Số trang / logo tách xa phần chữ không được tính; chữ dưới gạch dày hơn NOTE_DENSITY lần."""
    layout = _layout(body_lines=20, note_lines=4)
    assert len(_drop_furniture(layout["lines"], [layout["rule"][0]])) == 24
    single = _layout(body_lines=20, note_lines=1)
    single["lines"].pop()  # chỉ một dòng chú thích, không có số trang ở cuối: dòng đó được giữ
    assert len(_drop_furniture(single["lines"], [single["rule"][0]])) == 21
    target = note_chars_from_layout(layout, 2400)
    assert abs(target - 2400 * 1.17 * 4 / (20 + 1.17 * 4)) < 1
    assert note_chars_from_layout({"w": 800, "rule": None, "lines": layout["lines"]}, 2400) is None


def test_cat_chu_thich_theo_so_ky_tu_uoc_tu_anh():
    """
    Cắt ở dòng mang dấu chú gần số ký tự ước nhất; phần không có dấu chú chỉ nhận khi trang trước còn chú thích dở; gạch dài không
    nhận phần không có dấu chú.
    """
    body = [["Thân bài " * 40 + "kết thúc ở đây¹."], ["Đoạn thân bài thứ hai " * 10 + "cũng hết²."]]
    notes = [["1. Ghi chú thứ nhất khá dài " * 3], ["2. Ghi chú thứ hai " * 2]]
    blocks = body + notes
    size = sum(len("".join(ln.split())) for b in notes for ln in b)
    assert split_by_rule(blocks, size * 1.2, note_open=False) == (body, notes)
    assert split_by_rule(blocks, size * 4, note_open=False) is None  # lệch quá xa: giữ nguyên trang
    tail = [["của Việt Nam và các nước láng giềng trong khu vực " * 2]]
    size = sum(len("".join(ln.split())) for ln in tail[0])
    assert split_by_rule(body + tail, size, note_open=False) is None  # không dấu chú, trang trước không còn chú thích dở: giữ
    assert split_by_rule(body + tail, size * 1.25, note_open=True) == (body, tail)
    assert split_by_rule(body + tail, size, note_open=True, wide=True) is None


def test_xoa_so_danh_dau_chu_thich_giu_so_mu_don_vi():
    """Số mũ sau chữ bị xoá, m² / km³ / x² giữ; số thường dính chữ chỉ xoá khi có chú thích cùng số; "(1)" sau khoảng trắng giữ."""
    text = "Biển Đông². Diện tích 180.000 km², 5 m² và x². Hiệp định Pari1, “độc lập”2 và ý (1) rồi (2)."
    out = strip_note_refs(text, {"1", "2"})
    assert out == "Biển Đông. Diện tích 180.000 km², 5 m² và x². Hiệp định Pari, “độc lập” và ý (1) rồi (2)."
    assert strip_note_refs("Khí CO2 và H2O, mục 1.", {"2"}) == "Khí CO2 và H2O, mục 1."
    assert strip_note_refs("tờ báo¹* và câu*.", {"*"}) == "tờ báo và câu."


def test_bo_chu_st_lac_do_logo():
    """Chữ "ST" lạc ở cuối dòng / giữa hai chữ thường / riêng một dòng bị bỏ; "ST" trong cụm viết hoa được giữ."""
    assert strip_stray_logo("Ngài kính mến! ST") == "Ngài kính mến!"
    assert strip_stray_logo("S. 82] ST bình cho việc") == "S. 82] bình cho việc"
    assert strip_stray_logo("Công ty ST GROUP") == "Công ty ST GROUP"


def test_clean_book_bo_chu_thich_theo_gach_va_noi_cau_vat_trang():
    """Có bố cục trang: chú thích dưới gạch (cả đuôi chú thích sang trang sau) bị bỏ, câu thân bài vắt trang được nối, số đánh dấu bị xoá."""
    body1 = "Nhà nước ban hành các văn bản pháp luật về biển¹. " * 6 + "Việt Nam và Liên Xô ký Hiệp ước Hữu nghị và"
    note1 = "1. Năm 1977 Chính phủ ra Tuyên bố về lãnh hải và vùng đặc quyền kinh tế của Việt Nam " * 3 + "cùng các văn bản"
    body2 = "Hợp tác toàn diện vào năm 1978. " * 8
    note2 = "khác về chủ quyền trên biển, đảo của Việt Nam trong giai đoạn này " * 2
    pages = _book([f"{body1}\n\n{note1}", f"hợp tác. {body2}\n\n{note2}"])

    def lay(body: str, note: str) -> dict:
        n_body = len("".join(body.split())) / 86  # dòng thân bài rộng 600 px chứa khoảng 86 ký tự
        lines = [[100 + 30 * k, 125 + 30 * k, 100, 700] for k in range(max(1, round(n_body)))]
        y = lines[-1][1] + 20
        n_note = len("".join(note.split())) / 1.17 / 86
        lines += [[y + 20 + 25 * k, y + 40 + 25 * k, 100, 700] for k in range(max(1, round(n_note)))]
        return {"w": 800, "rule": [y, 100, 250], "lines": lines}

    layout = [None] * 10 + [lay(body1, note1), lay("hợp tác. " + body2, note2)] + [None] * 3
    stats: dict = {}
    text = clean_book(pages, stats, layout)
    assert "Tuyên bố về lãnh hải" not in text and "chủ quyền trên biển" not in text
    assert "Hữu nghị và hợp tác. Hợp tác toàn diện" in text
    assert "biển¹" not in text and "về biển." in text
    assert stats["footnote_pages_rule"] == 2


def test_cat_lay_ca_chu_thich_so_lien_truoc():
    """Điểm cắt rơi vào chú thích "2*" mà dòng trên là "1*": lấy cả "1*" (trang 1299:889)."""
    body = [["Thân bài của bức thư " * 20 + "kết thúc."]]
    blocks = body + [["1* - Hát-xơ-phen."], ["2* Trong nguyên bản có lẽ đã viết sai.", "3* - A-xinh."]]
    target = len("".join("2* Trong nguyên bản có lẽ đã viết sai.3* - A-xinh.".split()))
    assert split_by_rule(blocks, target, note_open=False) == (body, blocks[1:])


def test_lui_diem_cat_qua_chu_thich_gop_so_va_hai_so_1():
    """Chú thích "2, 3, 6, 7." nằm giữa "1." và "4." vẫn bị lấy hết; hai dòng "1." liền nhau cũng vậy."""
    body = [["Thân bài " * 60 + "hết ý⁹."]]
    notes = [["1. Hồ Chí Minh: Toàn tập, Sđd, t.11, tr.264.", "2, 3, 6, 7. Hồ Chí Minh: Toàn tập, Sđd, t.4, tr.280.",
              "4. Hồ Chí Minh: Toàn tập, Sđd, t.15, tr.130."]]
    assert split_by_rule(body + notes, 40, note_open=False) == (body, notes)
    twice = [["1. Hồ Chí Minh: Toàn tập, Sđd, t. 5, tr. 301.", "1. Hồ Chí Minh: Toàn tập, Sđd, t. 15, tr. 622."]]
    assert split_by_rule(body + twice, 36, note_open=False) == (body, twice)


def test_bo_chu_thich_trich_dan_lac_giua_trang_giu_muc_chu_thich_cuoi_sach():
    """Dòng trích dẫn nằm trước một khối thân bài bị bỏ; trang toàn chú thích (mục "Chú thích" cuối sách) giữ nguyên."""
    page = f"{FILL}\n\n1. Hồ Chí Minh: Toàn tập, Sđd, t.5, tr.498-499 (B.T).\n\nSáu điều Bác Hồ dạy nghe rất giản dị."
    text = clean_book(_book([page]))
    assert "Sđd" not in text and "rất giản dị." in text
    notes = "\n".join(f"{i}. Hồ Chí Minh: Toàn tập, Sđd, t.5, tr.{100 + i}." for i in range(1, 9))
    assert "tr.105" in clean_book(_book([f"CHÚ THÍCH\n{notes}"]))


def test_xoa_dau_chu_so_sao_va_so_trang_dinh_logo():
    """"opus1*", "QUÂN Y¹)" được xoá; "bèo nheo. 163 ST" bỏ cả số trang lẫn logo."""
    assert strip_note_refs("materiem superabat opus1*, tác giả1* viết QUÂN Y¹)", set()) == "materiem superabat opus, tác giả viết QUÂN Y"
    assert strip_stray_logo("Không nên hàm hồ, bèo nheo. 163 ST") == "Không nên hàm hồ, bèo nheo."


def test_xoa_so_danh_dau_viet_thanh_chu_so_thuong_giu_so_that():
    """Số dính sau ngoặc kép, từ có dấu, tên phiên âm bị xoá; "CO2", "G20", "2đ50", "là25 km", mã và năm giữ nguyên."""
    marked = "“dân chủ”2, thủy thủ266. (mật)732 của Lúc-xăm-bua556, đại hội736."
    assert strip_note_refs(marked, set()) == "“dân chủ”, thủy thủ. (mật) của Lúc-xăm-bua, đại hội."
    kept = 'Khí CO2, nhóm G20, giá 2đ50 một thùng, dài là25 km, từ năm1945, số "1945" và COVID-19, tiêm kích SU30.'
    assert strip_note_refs(kept, set()) == kept


def test_dau_chu_thieu_dau_cham_chi_nhan_khi_than_bai_co_dau_tham_chieu():
    """"1 Khoảng ..." và "I. ..." dưới gạch là chú thích khi thân bài có dấu tham chiếu; không có thì giữ nguyên."""
    note = [["1 Khoảng 375.000 nhân viên quân sự và dân sự thuộc Bộ Tư lệnh. " * 3]]
    size = len("".join(note[0][0].split()))
    marked = [["Mỹ chú trọng sử dụng các Bộ Chỉ huy khu vực¹ như công cụ. " * 8]]
    plain = [["Mỹ chú trọng sử dụng các Bộ Chỉ huy khu vực như công cụ. " * 8]]
    assert split_by_rule(marked + note, size, note_open=False) == (marked, note)
    assert split_by_rule(plain + note, size, note_open=False) is None


def test_so_mu_sau_nam_bi_xoa_luy_thua_duoc_giu():
    """"1866⁵⁰⁸", "ch. 18¹⁸²" là dấu chú; "10²³", "10⁵" là luỹ thừa; "187 ST" giữa câu bị bỏ."""
    assert strip_note_refs("nội chiến năm 1866⁵⁰⁸, ch. 18¹⁸² viết", set()) == "nội chiến năm 1866, ch. 18 viết"
    assert strip_note_refs("khoảng 10²³ hạt và 10⁵ đồng", set()) == "khoảng 10²³ hạt và 10⁵ đồng"
    assert strip_stray_logo("Hoa Kỳ chấp nhận 187 ST lập trường bốn điểm") == "Hoa Kỳ chấp nhận lập trường bốn điểm"


def test_vien_duoi_bang_chi_co_so_trang_ben_duoi_khong_phai_gach_chu_thich():
    """Dòng chữ đầu tiên dưới gạch ở quá xa (số trang sau viền bảng) thì không ước chú thích; dấu chú lỏng không dùng với gạch dài."""
    layout = _layout(body_lines=20, note_lines=3)
    y = layout["rule"][0]
    layout["lines"] = [ln for ln in layout["lines"] if ln[1] <= y] + [[y + 200, y + 220, 100, 160]]
    assert note_chars_from_layout(layout, 2000) is None
    rows = [["Bảng tiểu sử¹ " * 30], ["17 ĐÀO HỒNG LAN " * 3]]
    assert split_by_rule(rows, 40, note_open=False, wide=True) is None


def test_so_mu_sau_ten_phien_am_va_trich_dan_lac_thieu_dau_cham():
    """"I-ta-li-a²²" bị xoá số, biến "x²" giữ; dòng "1 Hồ Chí Minh: ... Sđd ... tr." lạc giữa trang bị bỏ."""
    assert strip_note_refs("ở I-ta-li-a²² và Cô-li-a¹) khi x² = 4", set()) == "ở I-ta-li-a và Cô-li-a khi x² = 4"
    page = f"{FILL}\n\n1 Hồ Chí Minh: Toàn tập, Sđd, t. 12, tr. 674-675.\n\nKhảo sát ý kiến của sinh viên."
    text = clean_book(_book([page]))
    assert "Sđd" not in text and "Khảo sát ý kiến" in text


def test_bo_thu_muc_cuoi_sach_va_cuoi_bai():
    """Trang mang tiêu đề thư mục bị bỏ cả trang; "TÀI LIỆU THAM KHẢO" giữa trang bỏ cùng các mục, bài sau vẫn còn."""
    refs = "TÀI LIỆU THAM KHẢO 341\n\n1. Lê Văn A: Sách một, Nxb. Trẻ, Hà Nội, 2012.\n\n2. Trần B: Sách hai, Nxb. Tư pháp, 2006."
    assert "Sách một" not in clean_book(_book([refs]))
    mid = (f"{FILL}\n\nTÀI LIỆU THAM KHẢO\n\n[1] Văn kiện Đại hội, Nxb. Chính trị quốc gia, Hà Nội, 2021.\n\n"
           "[2] https://dangcongsan.vn/bai-viet.\n\nPHÁT HUY GIÁ TRỊ DI SẢN\n\nBài tiếp theo bàn về di sản văn hóa của tỉnh.")
    text = clean_book(_book([mid]))
    assert "Văn kiện" not in text and "dangcongsan" not in text and "Bài tiếp theo" in text and "DI SẢN" in text


def test_giu_chu_thich_va_chi_dan_ten_nguoi_cat_so_trang_va_so_thu_tu():
    """Mục "Chú thích" / "Chỉ dẫn tên người" giữ văn, bỏ số trang tra cứu cuối mục và số thứ tự đầu chú thích; năm giữ nguyên."""
    notes = ("CHÚ THÍCH 997\n\n507 Mác có ý nói đến bài báo đăng trên tờ báo Mỹ, trong đó biện minh cho sự cấu kết của hai người. - 626.\n\n"
             "1848 là năm cách mạng nổ ra ở nhiều nước châu Âu, mở đầu từ nước Pháp rồi lan sang Đức và Áo. -780, 781.")
    text = clean_book(_book([notes]))
    assert "Mác có ý nói" in text and "507" not in text and "626" not in text and "780" not in text and "1848 là năm" in text
    names = ("Bản chỉ dẫn tên người 612\n\nBen-nét (Bennett), Giêm-xơ (1795 - 1872) - nhà báo Mỹ, người sáng lập và xuất bản báo ở "
             "Niu Oóc. -634, 755.\n\nRu-xan-ca - xem Li-a-đốp. - 7.")
    text = clean_book(_book([names]))
    assert "(1795 - 1872)" in text and "634" not in text and "755" not in text


def test_tieu_de_bai_sau_danh_muc_tai_lieu_khong_bi_bo():
    """Tiêu đề viết hoa kết thúc bằng năm, đứng ngay sau danh mục tài liệu, không bị coi là mục thư mục."""
    blocks = [["TÀI LIỆU THAM KHẢO"], ["1. Lê A: Sách, Nxb. Trẻ, 2012.", "2. Trần B: Sách hai, Nxb. Tư pháp, 2006."],
              ["NGUYỄN ÁI QUỐC CHUẨN BỊ CÁC ĐIỀU KIỆN (1920-1930)"], ["Thân bài của bài sau."]]
    kept, _, active = drop_ref_list(blocks)
    assert kept == blocks[2:] and not active


def test_muc_chi_dan_ngan_cung_bo_so_trang_muc_xem_bi_bo():
    """Mục ngắn vẫn cắt số trang; mục chỉ trỏ sang tên khác bị bỏ."""
    names = ("Bản chỉ dẫn tên người 738\n\nNi-cô-lai I (1796 - 1855) - hoàng đế Nga (1825 - 1855).- 202, 203, 214.\n\n"
             "Ru-xan-ca - xem Li-a-đốp, M. N. - 7.\n\nBen-nét (Bennett), Giêm-xơ (1795 - 1872) - nhà báo Mỹ. -634, 755.")
    text = clean_book(_book([names]))
    assert "hoàng đế Nga (1825 - 1855)." in text and "202" not in text and "Ru-xan-ca" not in text and "634" not in text
