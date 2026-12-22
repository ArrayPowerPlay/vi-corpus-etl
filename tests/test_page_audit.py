"""Kiểm tra các luật theo chữ của vi_corpus.giao_trinh.page_audit (GB-20): bọc chữ LaTeX, chữ giãn, công thức bịa, mất dấu, thiếu chữ so với ảnh."""

from vi_corpus.giao_trinh.page_audit import doc_stats, latex_measures, page_reasons, text_measures

VI_PAGE = ("Thuật toán ở trên là sử dụng tư tưởng của thuật toán tìm kiếm chiều sâu. Giải thuật này còn ra xa với thuật toán tối ưu. "
           "Tuy nhiên cũng chứng minh được có tồn tại thuật toán nhận diện deadlock. ") * 4
DOC = {"accent_median": 0.6, "latex_median": 0.0, "wpl_median": 11.0}


def _m(text: str, img_lines=None) -> dict:
    """Số đo trang kèm số dòng ảnh giả định."""
    m = text_measures(text, None)
    m["img_lines"], m["dup_short"] = img_lines, False
    return m


def test_trang_tot_khong_co_ly_do():
    """Trang văn xuôi tiếng Việt bình thường, có công thức thật, đủ chữ so với ảnh: không lý do nào."""
    t = VI_PAGE + "\n\n$$E = mc^2$$\n\nvới $m$ là khối lượng."
    assert page_reasons(_m(t, img_lines=10), DOC) == []


def test_boc_chu_latex():
    """Dòng chữ thường bọc $$\\text{}$$ từ 2 khối trở lên là boc_chu_latex; khối công thức thật không tính."""
    t = "$$\\text { động giáo dục cũng như cung cho người học }$$\n$$\\text { hình thành kỹ năng và tư duy chiến lược }$$\n$$\\frac{a}{b}$$"
    m = latex_measures(t)
    assert m["n_textwrap"] == 2 and m["n_display"] == 3
    assert "boc_chu_latex" in page_reasons(_m(t), DOC)


def test_chu_gian_va_cong_thuc_bia():
    """\\mathrm{t r e n ~ c o ...} là chu_gian; $$\\frac{1}{\\sqrt{x}}$$ là cong_thuc_bia và thiếu chữ so với 30 dòng ảnh."""
    assert latex_measures("\\mathrm { t r e n ~ c o ~ s o ~ c u a ~ h o c }")["spaced"]
    r = page_reasons(_m("$$\\frac { 1 } { \\sqrt { x } }$$", img_lines=30), DOC)
    assert "cong_thuc_bia" in r and "thieu_chu" in r


def test_mat_dau_chi_trong_sach_tieng_viet():
    """Trang không dấu dài trong sách tiếng Việt là mat_dau; sách tiếng Anh (trung vị có dấu thấp) thì không."""
    t = "tren co so cua hoc thuyet nay chung ta thay rang " * 10
    assert "mat_dau" in page_reasons(_m(t), DOC)
    assert "mat_dau" not in page_reasons(_m(t), {**DOC, "accent_median": 0.0})


def test_doc_stats_trung_vi():
    """Trung vị sách tính trên trang >= 30 từ, số từ / dòng ảnh chỉ khi có dòng ảnh."""
    pages = [_m(VI_PAGE, img_lines=10) for _ in range(3)]
    s = doc_stats(pages)
    assert s["accent_median"] > 0.5 and s["wpl_median"] > 5


def test_loi_bao_trang_trang_ban_dai_la_rong():
    """Lời báo trang trắng bản dài (~500-750 ký tự, tầng rp110) vẫn là rỗng (GB-20); trang tiếng Việt mở đầu giống vậy thì không."""
    from vi_corpus.ocr_bakeoff.guard import is_blank_note
    note = ("The provided image appears to be entirely blank or contains no discernible text, figures, tables, equations, or any other "
            "content that can be transcribed. There are no visible characters, words, numbers, symbols, diagrams, or structural elements "
            "such as headers, footers, page numbers, or mathematical expressions. Let me know if you'd like help troubleshooting why the "
            "image didn't load correctly! There is nothing else to transcribe here.")
    assert len(note) > 400 and is_blank_note(note)
    assert not is_blank_note(note + " Chương 1. Giới thiệu")


def test_bo_chan_bat_dau_ra_hong_che_do_latex():
    """guard_page (GB-20): chữ bọc $$\\text{}$$, chữ giãn, cả trang thành công thức bịa bị báo; trang có công thức thật kèm văn xuôi thì không."""
    from vi_corpus.ocr_bakeoff.guard import guard_page
    wrap = "$$\\text { động giáo dục cũng như cung cho người học }$$\n$$\\text { hình thành kỹ năng và tư duy chiến lược }$$"
    assert "latex_text" in guard_page({"text": wrap, "raw": wrap})
    spaced = VI_PAGE + "\\mathrm { t r e n ~ c o ~ s o ~ c u a ~ h o c }"
    assert "latex_spaced" in guard_page({"text": spaced, "raw": spaced})
    fake = "$$\\frac { 1 } { \\sqrt { x } }$$"
    assert {"math_only", "fake_formula"} <= set(guard_page({"text": fake, "raw": fake}))
    good = VI_PAGE + "\n\n$$E = mc^2$$\n\nvới $m$ là khối lượng."
    assert guard_page({"text": good, "raw": good}) == []
