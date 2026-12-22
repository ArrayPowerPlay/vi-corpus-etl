"""
Kiểm GB-12: đổi chữ mã VNI sang Unicode (vi_corpus.common.vni), dò chữ hỏng trên trang Word của giáo trình (check_office_pages), nhận văn bản pháp luật
theo tên file (is_legal_doc) và miễn kiểm tra lặp cho chúng ở bước xoá dòng lặp (lines.clean_rows) và stage quality (score_metrics). Câu mẫu lấy từ
file thật của giao_trinh_bo_sung_v1. Không cần mạng, GPU.
"""

import json
import unicodedata

from tests.test_pipeline import make_cfg
from vi_corpus.common.garbled import REASON_PAGE
from vi_corpus.common.vni import convert_vni_lines, vni_to_unicode
from vi_corpus.giao_trinh.extract import GIAO_TRINH_THRESHOLDS, METHOD_GARBLED, check_office_pages
from vi_corpus.giao_trinh.records import is_legal_doc
from vi_corpus.pipeline.lines import clean_rows, repeat_exempt
from vi_corpus.pipeline.quality import compute_metrics, score_metrics

UNI = "chất chống ăn mòn, chất diệt khuẩn và một số phụ gia đặc biệt; Đảng Cộng sản, nước, người, nghĩa, chỉ, định, thực tiễn, ý thức"
VNI = "chaát choáng aên moøn, chaát dieät khuaån vaø moät soá phuï gia ñaëc bieät; Ñaûng Coäng saûn, nöôùc, ngöôøi, nghóa, chæ, ñònh, thöïc tieãn, yù thöùc"
VOCAB = frozenset(w.strip(",;").lower() for w in UNI.split())


def test_vni_doi_dung_bang_ma():
    """Nguyên âm + ký tự dấu VNI (mũ, trăng, thanh) và ký tự đứng riêng (ñ ö ô ò æ ó) ra đúng chữ Unicode."""
    assert vni_to_unicode(VNI) == UNI
    assert vni_to_unicode("ÑAÛNG COÄNG SAÛN VIEÄT NAM") == "ĐẢNG CỘNG SẢN VIỆT NAM"


def test_vni_theo_tung_tu_khong_doi_chu_unicode_dung():
    """Dòng lẫn chữ Unicode đúng ("có", "phóng") với chữ VNI: chỉ đổi từ VNI; văn bản Unicode thuần không bị đổi."""
    vocab = VOCAB | {"có", "phóng"}
    fixed, n = convert_vni_lines("có " + VNI + " phóng", vocab)
    assert fixed == "có " + UNI + " phóng" and n > 10
    assert convert_vni_lines(UNI + " có phóng", vocab) == (UNI + " có phóng", 0)
    nfd = unicodedata.normalize("NFD", "quốc gia, dưỡng, ngoài")  # chữ tách dấu của docx không bị đổi nhầm ("quô" -> "quơ")
    assert convert_vni_lines(nfd, vocab | {"quốc", "gia", "dưỡng", "ngoài", "quơ", "dững"}) == ("quốc gia, dưỡng, ngoài", 0)
    typo = "bồi dưõng cán bộ, tăng ngưõng; goài ra"  # lỗi gõ của chữ Unicode: từ có ư không phải VNI, một từ lẻ trên dòng không đổi
    assert convert_vni_lines(typo, vocab | {"dững", "ngững", "gồi"}) == (typo, 0)


def test_dong_vni_doi_ca_tu_hop_le_hai_nghia():
    """Trong dòng VNI, "bò" (VNI của "bị") cũng được đổi dù "bò" là âm tiết hợp lệ; dòng Unicode có "bò" thì giữ nguyên."""
    vocab = VOCAB | {"bò", "bị", "ô", "nhiễm", "không", "khí", "con", "ăn", "cỏ", "ơ"}
    assert convert_vni_lines("khoâng khí bò oâ nhieãm", vocab)[0] == "không khí bị ô nhiễm"
    vocab |= {"độc", "là", "có"}
    mixed = "con bò là của nhà, có chaát ñoäc"  # 2 từ chắc chắn VNI / 5 từ có dấu Latin-1 (bò, là, có, chaát, ñoäc): chưa đủ nửa, giữ nguyên
    assert convert_vni_lines(mixed, vocab) == (mixed, 0)
    assert convert_vni_lines("con bò, chaát ñoäc", vocab)[0] == "con bị, chất độc"  # 2 / 3: dòng VNI, "bò" đổi theo


def test_trang_word_vni_duoc_sua_trang_hong_bi_bo_slide_khong_doi():
    """Trang docx mã VNI được đổi (giữ bản gốc ở pre_vni_text); trang docx còn hỏng thành method garbled; trang pptx không bị dò."""
    broken = "Khồùp nọỳi truỷc loaỷi õộa õổồỹc duỡng õóứ nọỳi truỷc õọỹng cồ vaỡ truỷc maùy bồm coù cuỡng voỡng quay " * 3
    pages = [{"text": "\n".join([VNI] * 3), "method": "docx"}, {"text": broken, "method": "docx"}, {"text": broken, "method": "pptx"}]
    check_office_pages(pages, VOCAB, GIAO_TRINH_THRESHOLDS)
    assert pages[0]["text"] == "\n".join([UNI] * 3) and pages[0]["pre_vni_text"] == "\n".join([VNI] * 3) and pages[0]["vni_words"] > 0
    assert pages[1]["method"] == METHOD_GARBLED and pages[1]["text"] == "" and pages[1]["reason"] == REASON_PAGE and pages[1]["garbled_text"] == broken
    assert pages[2] == {"text": broken, "method": "pptx"}


def test_nhan_van_ban_phap_luat_theo_ten_file():
    """Luật, bộ luật, nghị định, thông tư, QCVN được nhận; giáo trình / bài giảng về pháp luật và tên có "TT HCM" thì không."""
    for name in ("x/BLHS 2015.doc", "Nghị định-45-2022-NĐ-CP.docx", "08-2017-TT-BXD-QL CTR.doc", "QCVN 01-1_2024-BYT.pdf",
                 "luat_phong_chong_tham_sua_doi_2012.doc", "LUẬT XUẤT BẢN 2012.pdf", "THÔNG TƯ-41-2018-BYT.doc", "2020 Nghi dinh 30.signed.pdf"):
        assert is_legal_doc(name), name
    for name in ("Giáo trình Pháp luật đại cương hcmussh - 2018.pdf", "BAI_GIANG_LUAT_CHINHSACH_MT_SV.docx", "GIÁO TRÌNH TTHCM - KHÔNG CHUYÊN.pdf",
                 "TT HCM.pdf", "Pháp luật và đạo đức báo chí.pdf"):
        assert not is_legal_doc(name), name


def _legal_row(text: str, legal: bool) -> dict:
    """Bản ghi giáo trình tối thiểu cho clean_rows, có hoặc không có meta doc_type=legal."""
    return {"source_key": "giao_trinh", "text": text, "meta": json.dumps({"doc_type": "legal"} if legal else {})}


def test_van_ban_phap_luat_khong_bi_xoa_dong_lap():
    """Dòng ngắn lặp ("a) Có tổ chức;") bị xoá ở văn bản thường nhưng giữ ở văn bản pháp luật."""
    body = "\n".join(f"Điều {i}. Tội danh thứ {i} theo quy định của bộ luật này được xử lý như sau đây.\na) Có tổ chức;\nb) Phạm tội 02 lần trở lên;"
                     for i in range(1, 6))
    rows = [_legal_row(body, legal=True), _legal_row(body, legal=False)]
    assert repeat_exempt(rows[0]) and not repeat_exempt(rows[1])
    clean_rows(rows, make_cfg())
    assert rows[0]["text"].count("a) Có tổ chức;") == 5
    assert rows[1]["text"].count("a) Có tổ chức;") == 1


def test_van_ban_phap_luat_mien_ma_lap_nhung_van_bat_vong_lap_that():
    """Văn bản lặp theo khuôn: thường bị repetitive / repeated_ngrams, văn bản pháp luật thì không; vòng lặp thật (rep_trigram_raw >= 0,8) vẫn bị loại."""
    text = " ".join(f"h) Phạt tiền từ {i}0.000.000 đồng đến {i}5.000.000 đồng đối với trường hợp đưa vào lãnh thổ Việt Nam chất thải rắn thông thường;"
                    for i in range(1, 9))
    m = compute_metrics(text)
    profile = make_cfg().profile("giao_trinh")
    plain = score_metrics(m, "vi", profile, 0.99, "{}")[1]
    legal = score_metrics(m, "vi", profile, 0.99, "{}", repeat_ok=True)[1]
    assert {"repetitive", "repeated_ngrams"} & set(plain)
    assert not {"repetitive", "repeated_ngrams", "dup_lines_some", "duplicate_lines"} & set(legal)
    loop = compute_metrics("điều khoản này " * 200)
    assert "repeated_ngrams" in score_metrics(loop, "vi", profile, 0.99, "{}", repeat_ok=True)[1]


def test_vietocr_local_dir(tmp_path, monkeypatch):
    """Có đủ base.yml, vgg-transformer.yml, vgg_transformer.pth trong VIETOCR_DIR thì nạp tại chỗ, không tải mạng."""
    import zipfile

    from vi_corpus.common import ocr

    (tmp_path / "base.yml").write_text("vocab: abc\ndevice: cpu\n", encoding="utf-8")
    (tmp_path / "vgg-transformer.yml").write_text("backbone: vgg19_bn\nweights: https://vocr.vn/x.pth\n", encoding="utf-8")
    monkeypatch.setenv("VIETOCR_DIR", str(tmp_path))
    with zipfile.ZipFile(tmp_path / "vgg_transformer.pth", "w") as z:
        z.writestr("data", "x")
    cfg, local = ocr.load_rec_config()
    assert local and cfg["weights"] == str(tmp_path / "vgg_transformer.pth")
    assert cfg["vocab"] == "abc" and cfg["backbone"] == "vgg19_bn"
    (tmp_path / "vgg_transformer.pth").write_bytes(b"hong")
    import pytest

    with pytest.raises(RuntimeError):
        ocr.load_rec_config()


def test_xoay_thu_ve_trang_o_luong_chinh(monkeypatch):
    """Trang nghi xoay được vẽ ở luồng chính (pymupdf không an toàn đa luồng: vẽ song song làm tiến trình chết "double free")."""
    import io
    import threading

    from PIL import Image

    from vi_corpus.common import ocr_cascade as oc

    buf = io.BytesIO()
    Image.new("RGB", (20, 30), (255, 255, 255)).save(buf, format="PNG")
    png = buf.getvalue()
    threads = []

    def fake_image(page, render=False):
        """Ghi lại luồng đang vẽ trang."""
        threads.append(threading.current_thread() is threading.main_thread())
        return png, "png"

    class Flagging:
        """Chuỗi engine giả: trang nào cũng bị loại, nên trang nào cũng phải xoay thử."""

        tiers = []

        def page(self, image, ext="jpg"):
            """Luôn trả trang bị loại."""
            return {"text": "", "status": "flagged", "tier": "vlm", "rejected_text": "xx"}

    monkeypatch.setattr(oc, "page_image_for_vlm", fake_image)
    out = oc.CascadePageOcr(Flagging(), concurrency=4, vocab=frozenset({"xin", "chào"})).ocr_pages([object()] * 6)
    assert len(out) == 6 and len(threads) == 12 and all(threads)


def test_ve_trang_hong_khong_dung_luot(monkeypatch):
    """Vẽ trang hỏng (MuPDF chết trong tiến trình con): trang một ảnh lấy ảnh nhúng, trang nhiều ảnh bị loại render_crash, không xoay thử."""
    import io

    import pymupdf
    from PIL import Image

    from vi_corpus.common import ocr_cascade as oc

    buf = io.BytesIO()
    Image.new("RGB", (20, 30), (0, 0, 0)).save(buf, format="JPEG")
    doc = pymupdf.open()
    one = doc.new_page(width=20, height=30)
    one.insert_image(one.rect, stream=buf.getvalue())
    two = doc.new_page(width=20, height=30)
    two.insert_image(pymupdf.Rect(0, 0, 10, 30), stream=buf.getvalue())
    two.insert_image(pymupdf.Rect(10, 0, 20, 30), stream=buf.getvalue())
    monkeypatch.setattr(oc, "render_page", lambda page, dpi=200: None)
    calls = []

    class Stub:
        """Chuỗi engine giả: ghi lại định dạng ảnh nhận được."""

        tiers = []

        def page(self, image, ext="jpg"):
            """Trả chữ cố định."""
            calls.append(ext)
            return {"text": "xin chào", "status": "ok", "tier": "vlm"}

    out = oc.CascadePageOcr(Stub(), concurrency=2, vocab=frozenset({"xin"})).ocr_pages([doc[0], doc[1]], render=[True, True])
    assert out[0]["status"] == "ok" and calls == ["jpg"]
    assert out[1]["status"] == "flagged" and out[1]["reason_ocr"] == oc.RENDER_CRASH and out[1]["text"] == ""


def test_khoi_phuc_u_bo_qua_ky_hieu_muc_liet_ke():
    """Ký hiệu mục "c- Tháo bơm", "C-Ưa mặn", "Điểm d- Khoản", "L-A2bu", "d- uống" đầu dòng giữ nguyên; "N-ỚC", "n-ớc", "Nh- ợc", "t- liệu" vẫn được sửa (GB-11)."""
    from vi_corpus.vjol.hyphen_fix import restore_u_in_pages

    vocab = frozenset("nước như nhược ưa tháo bơm kiểm tra uống ăn tư liệu cư dân lưa điểm khoản điều cấp và mưa".split())
    keep = ["a- Kiểm tra\nb- Tháo bơm c- Tháo bơm\nd- Tháo bơm", "B-Di động\n  C-Ưa mặn", "δ\nL-A2bu\nB", "Điểm d- Khoản 2- Điều 140", "d- uống\nb- ăn"]
    for t in keep:
        assert restore_u_in_pages([t], vocab)[0] == [t], t
    assert restore_u_in_pages(["CẤP N-ỚC và Nh- ợc điểm: n-ớc m-a"], vocab)[0] == ["CẤP NƯỚC và Nhược điểm: nước mưa"]
    assert restore_u_in_pages(["t- liệu và c- dân"], vocab)[0] == ["tư liệu và cư dân"]
    assert restore_u_in_pages(["các\nt- liệu và c- dân"], vocab)[0] == ["các\ntư liệu và cư dân"]  # đầu dòng do ngắt dòng vẫn sửa


def test_ban_ghi_giao_trinh_khoi_phuc_u(tmp_path):
    """Bản ghi giáo trình sửa "n-ớc" thành "nước" và ghi meta u_restored (GB-11)."""
    import json

    from vi_corpus.common.registry import SOURCES
    from vi_corpus.giao_trinh.extract import TEXT_DIR
    from vi_corpus.giao_trinh.records import SYLLABLES_REL, iter_records

    (tmp_path / SYLLABLES_REL).parent.mkdir(parents=True)
    (tmp_path / SYLLABLES_REL).write_text(json.dumps({"syllables": ["nước", "sạch", "trường", "học"]}), encoding="utf-8")
    (tmp_path / TEXT_DIR).mkdir(parents=True)
    page = {"text": "Cấp n-ớc sạch cho tr-ờng học. " * 20, "method": "tcvn3"}
    ck = {"sha256": "a" * 64, "paths": ["raw/x/a.pdf"], "format": "pdf", "pages": [page], "error": None, "skipped": None}
    (tmp_path / TEXT_DIR / ("a" * 64 + ".json")).write_text(json.dumps(ck, ensure_ascii=False), encoding="utf-8")
    rec = next(iter_records(SOURCES["giao_trinh"], tmp_path, with_meta=True))
    assert "n-ớc" not in rec["text"] and "nước sạch" in rec["text"] and "trường" in rec["text"]
    assert json.loads(rec["meta"])["u_restored"] == 40


def test_cong_khoi_phuc_u_giao_trinh():
    """Tài liệu không có dấu hiệu lỗi font ("n-ớc", "tr-ờng") thì không sửa: "V-A", mạch "L-C", "x - u" giữ nguyên (GB-11)."""
    from vi_corpus.giao_trinh.records import restore_u_giao_trinh

    vocab = frozenset("vưa lưc xưu ưu nước trường được".split())
    tech = ["Công suất biểu kiến đo bằng V-A, mạch L-C cộng hưởng, hàm x - u và y - u."]
    assert restore_u_giao_trinh(tech, vocab) == (tech, 0)
    font = ["n-ớc sạch, tr-ờng học, Đ-ợc cấp"]
    assert restore_u_giao_trinh(font, vocab)[0] == ["nước sạch, trường học, Được cấp"]


def test_cache_ocr_ghi_dan_khi_dung_giua_cuon(tmp_path, monkeypatch):
    """GB-13: lượt OCR bị dừng giữa một cuốn thì các trang đã đọc xong vẫn nằm trong cache, chạy lại chỉ OCR các trang còn thiếu."""
    import pytest

    import vi_corpus.common.pdf_text as pt
    from tests.test_ocr_vlm import make_cascade, ok
    from tests.test_vjol import page_no, scan_pdf
    from vi_corpus.common.ocr_cache import OcrCache
    from vi_corpus.common.ocr_cascade import CascadePageOcr
    from vi_corpus.ocr_bakeoff.cascade import EngineUnavailable

    monkeypatch.setattr(pt, "CACHE_SAVE_PAGES", 1)
    pdf = tmp_path / "sach.pdf"
    scan_pdf(pdf, 6)
    seen: list[int] = []

    def dies_at_4(image):
        """Đọc được trang 0-3; tới trang 4 thì engine hỏng như khi tiến trình bị dừng."""
        n = page_no(image)
        seen.append(n)
        if n >= 4:
            raise ImportError("dừng giữa chừng")
        return ok(f"Trang số {n} của cuốn sách được đọc đúng chính tả tiếng Việt có dấu đầy đủ.")

    def cache():
        """Cache của cuốn sách thử."""
        return OcrCache.for_pdf(tmp_path, "abc", "sig", "cache")

    with pytest.raises(EngineUnavailable):
        pt.extract_pdf(pdf, lambda: CascadePageOcr(make_cascade(dies_at_4), concurrency=1), ocr_cache=cache())
    assert len(cache()) == 4  # 4 trang đã xong được lưu dù cả lô chưa xong

    seen.clear()
    pages = pt.extract_pdf(pdf, lambda: CascadePageOcr(make_cascade(lambda im: ok(f"Trang mới {page_no(im)} đọc đúng chính tả tiếng Việt có dấu.")),
                                                        concurrency=1), ocr_cache=cache())
    assert all(p["method"] == "ocr_vlm" for p in pages) and len(cache()) == 6
    assert "Trang số 0" in pages[0]["text"] and "Trang mới 5" in pages[5]["text"]


def test_engine_qwen35_tat_suy_nghi():
    """GB-14: chuỗi Qwen3.5-9B dựng được (hai tầng VLM cùng mô hình, chung server), yêu cầu gửi kèm enable_thinking=false, khối <think> bị bỏ."""
    from vi_corpus.ocr_bakeoff.cascade import build_tiers
    from vi_corpus.ocr_bakeoff.engines import OpenAIEngine, load_engines, strip_think

    tiers = build_tiers(["qwen35_9b_mt4k", "qwen35_9b_rp110", "baseline"], load_engines(), port=8101)
    first, second = tiers[0].cfg, tiers[1].cfg
    assert first["model"] == second["model"] == "Qwen/Qwen3.5-9B" and second["base_url"] == first["base_url"] == "http://127.0.0.1:8101/v1"
    body = OpenAIEngine(second).payload_bytes(b"x", "png")
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and body["repetition_penalty"] == 1.1 and body["temperature"] == 0.0
    assert OpenAIEngine(first).payload_bytes(b"x", "png")["chat_template_kwargs"] == {"enable_thinking": False}
    assert strip_think("<think>\nxem ảnh\n</think>\n\nTrang một") == "Trang một"
    assert strip_think("<think>\nnghĩ mãi không xong") == "" and strip_think("Văn bản thường") == "Văn bản thường"
