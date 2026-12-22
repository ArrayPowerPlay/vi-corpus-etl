"""
Test cho bộ công cụ so sánh engine OCR (F-11, vi_corpus/ocr_bakeoff): khoảng cách sửa, adapter văn bản, đáp án theo thứ
tự đọc trên PDF dựng sẵn, chọn trang đầu cuối trên data root dựng sẵn, chấm điểm + quy tắc chọn, client API. Không cần
mạng hay GPU (engine thật được thay bằng engine giả).
"""

import io
import json
import random
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from vi_corpus.ocr_bakeoff import engines as eng
from vi_corpus.ocr_bakeoff.gt_diag import diagnose_gt, number_line_suspects
from vi_corpus.ocr_bakeoff.metrics import (
    ellipsis_runs,
    levenshtein,
    page_scores,
    paired_bootstrap,
    strip_diacritics,
)
from vi_corpus.ocr_bakeoff.pages import (
    analyze_page,
    is_landscape,
    parse_forced,
    prepare_pages,
    read_pages,
)
from vi_corpus.ocr_bakeoff.scoring import (
    Gates,
    capped_dist,
    page_bad_reason,
    score_bakeoff,
    throughput,
)
from vi_corpus.ocr_bakeoff.textnorm import to_plain

FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
needs_font = pytest.mark.skipif(not FONT.exists(), reason="thiếu font DejaVuSans (cần glyph tiếng Việt)")

SENT_L = "Người dân miền núi trồng chè trên những sườn đồi thoai thoải quanh năm."
SENT_R = "Cây lúa nước gắn bó với làng quê đồng bằng sông Hồng từ bao đời nay."
SENT_ONE = ("Giáo trình này trình bày những kiến thức cơ bản về kinh tế học vĩ mô, giúp sinh viên hiểu rõ các khái niệm "
            "tổng cầu, tổng cung, lạm phát và thất nghiệp — kèm ví dụ “thực tế” từ nền kinh tế Việt Nam…")


def _naive(a, b) -> int:
    """Levenshtein quy hoạch động thường, để đối chiếu."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def test_levenshtein_khop_quy_hoach_dong():
    """Bản song song bit cho cùng kết quả với quy hoạch động trên chuỗi và list từ ngẫu nhiên."""
    rng = random.Random(1)
    for _ in range(300):
        a = "".join(rng.choice("abcđê ") for _ in range(rng.randint(0, 80)))
        b = "".join(rng.choice("abcđê ") for _ in range(rng.randint(0, 80)))
        assert levenshtein(a, b) == _naive(a, b)
    assert levenshtein(["một", "hai", "ba"], ["một", "ba", "bốn"]) == 2
    assert strip_diacritics("Đường phố") == "Duong pho"


def test_page_scores_tach_loi_dau_va_thu_tu():
    """Mất dấu: CER > 0 nhưng CER bỏ dấu = 0. Đảo thứ tự: F1 túi từ = 1 nhưng WER > 0. Ký tự đặc biệt đếm đúng."""
    s = page_scores("Nguoi dan", "Người dân")
    assert s["char_dist"] > 0 and s["char_dist_nodiac"] == 0
    s = page_scores("b a", "a b")
    assert s["bow_f1"] == 1.0 and s["word_dist"] == 2
    s = page_scores("km2 “x”", "km² “x”")
    assert s["special_ref"] == {"²": 1, "“”": 2} and sum(s["special_hit"].values()) == 2
    assert s["special_ref_strict"] == {"²": 1, "“": 1, "”": 1} and sum(s["special_hit_strict"].values()) == 2


def test_special_recall_theo_lop_tuong_duong():
    """Nháy cong / gạch dài ra ASCII vẫn đúng; ² ra "2" sai; gạch nối ASCII vốn có trong đáp án không tính là engine giữ được."""
    ref = "kinh-tế 3 km² “a” – b — c"
    s = page_scores('kinh-tế 3 km2 "a" - b - c', ref)
    assert s["special_ref"] == {"²": 1, "“”": 2, "–—": 2}
    assert s["special_hit"] == {"²": 0, "“”": 2, "–—": 2}
    assert sum(s["special_hit_strict"].values()) == 0
    # engine bỏ hẳn gạch dài: gạch nối của "kinh-tế" không bù vào chỗ mất
    s = page_scores("kinh-tế 3 km² “a” b c", ref)
    assert s["special_hit"] == {"²": 1, "“”": 2, "–—": 0}
    # bỏ cả gạch nối lẫn gạch dài, nhưng ra nhiều gạch nối nơi khác: tối đa bằng số trong đáp án
    s = page_scores("a-b-c-d-e-f", "a – b")
    assert s["special_hit"] == {"–—": 1}


def test_paired_bootstrap_khoang_tin_cay():
    """A tệ hơn B rõ rệt trên mọi trang: khoảng tin cậy của hiệu nằm hẳn trên 0; hai engine như nhau: chứa 0."""
    den = [100] * 50
    d, lo, hi = paired_bootstrap([10] * 50, [2] * 50, den)
    assert d == pytest.approx(0.08) and lo > 0
    rng = random.Random(0)
    a = [rng.randint(0, 10) for _ in range(50)]
    d, lo, hi = paired_bootstrap(a, list(reversed(a)), den)
    assert lo <= 0 <= hi


def test_to_plain_cac_dinh_dang():
    """Markdown (bảng HTML và bảng "|", mũ <sup>, hàng rào) và JSON bố cục dots.ocr (cả khi bị cắt cụt) về văn bản thuần."""
    md = "```markdown\n# Chương 1\nDiện tích **3.000 km<sup>2</sup>**\n| a | b |\n|---|---|\n| 1 | 2 |\n```"
    assert to_plain(md, "markdown") == "Chương 1\nDiện tích 3.000 km²\na\nb\n1\n2"
    assert to_plain("<table><tr><td>Hà&nbsp;Nội</td><td>x</td></tr></table>", "markdown") == "Hà Nội\nx"
    full = json.dumps([{"bbox": [0, 0, 1, 1], "category": "Picture"},
                       {"bbox": [0, 0, 1, 1], "category": "Text", "text": "Câu **một**"}], ensure_ascii=False)
    assert to_plain(full, "dots_layout_json") == "Câu một"
    cut = '[{"bbox":[1,2,3,4],"category":"Text","text":"Đầu"},{"bbox":[1,2,3,4],"category":"Text","text":"dở'
    assert to_plain(cut, "dots_layout_json") == "Đầu"
    with pytest.raises(ValueError):
        to_plain("x", "lạ")


def _two_column_page(doc: "pymupdf.Document", header: bool = True) -> None:
    """Thêm một trang A4 hai cột chữ tiếng Việt (tuỳ chọn có tiêu đề vắt qua khe ở đầu trang)."""
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="dv", fontfile=str(FONT))
    if header:
        page.insert_textbox(pymupdf.Rect(50, 40, 545, 70), "TIÊU ĐỀ CHƯƠNG MỘT VẮT QUA HAI CỘT CỦA TRANG",
                            fontname="dv", fontsize=12)
    for k in range(6):
        y = 90 + k * 110
        page.insert_textbox(pymupdf.Rect(50, y, 285, y + 100), f"Trái {k}. " + SENT_L * 2, fontname="dv", fontsize=9)
        page.insert_textbox(pymupdf.Rect(310, y, 545, y + 100), f"Phải {k}. " + SENT_R * 2, fontname="dv", fontsize=9)


def _one_column_page(doc: "pymupdf.Document") -> None:
    """Thêm một trang A4 một cột chữ tiếng Việt có ký tự đặc biệt."""
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="dv", fontfile=str(FONT))
    for k in range(5):
        y = 60 + k * 150
        page.insert_textbox(pymupdf.Rect(50, y, 545, y + 140), f"Đoạn {k}. " + SENT_ONE, fontname="dv", fontsize=10)


@needs_font
def test_dap_an_trang_hai_cot_doc_het_cot_trai():
    """Trang hai cột có tiêu đề: cờ two_column, đáp án = tiêu đề, hết cột trái rồi cột phải."""
    doc = pymupdf.open()
    _two_column_page(doc)
    _one_column_page(doc)
    problem, gt, flags = analyze_page(doc[0])
    assert problem is None and flags["two_column"]
    assert gt.startswith("TIÊU ĐỀ")
    assert gt.index("Trái 5.") < gt.index("Phải 0.")
    problem, gt, flags = analyze_page(doc[1])
    assert problem is None and not flags["two_column"] and flags["special"]
    assert gt.index("Đoạn 0.") < gt.index("Đoạn 4.")


@needs_font
def test_trang_khong_hop_le_bi_loai():
    """Trang ít chữ hoặc tiếng Việt không dấu không làm đáp án."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname="dv", fontfile=str(FONT))
    page.insert_text((50, 80), "Ít chữ quá.", fontname="dv")
    assert analyze_page(doc[0])[0] == "few_chars"
    page = doc.new_page()
    page.insert_font(fontname="dv", fontfile=str(FONT))
    page.insert_textbox(pymupdf.Rect(50, 50, 545, 800), strip_diacritics(SENT_ONE) * 5, fontname="dv", fontsize=10)
    assert analyze_page(doc[1])[0] == "diacritics"


def _make_data_root(root: Path) -> None:
    """Data root nhỏ: 3 PDF giáo trình có lớp chữ, 2 sách stbook dạng ảnh (một là 1248)."""
    gt_dir = root / "raw/giao_trinh/kinh_te/vi_mo"
    gt_dir.mkdir(parents=True)
    for i in range(3):
        doc = pymupdf.open()
        _two_column_page(doc, header=i == 0)
        _one_column_page(doc)
        doc.save(gt_dir / f"gt{i}.pdf")
    cat = root / "raw/stbook/sach-hay"
    (cat / "content").mkdir(parents=True)
    books = []
    for pid, n in (("1248", 160), ("999", 30)):
        doc = pymupdf.open()
        buf = io.BytesIO()
        Image.new("RGB", (60, 90), "white").save(buf, format="JPEG")
        for _ in range(n):
            doc.new_page(width=60, height=90).insert_image(pymupdf.Rect(0, 0, 60, 90), stream=buf.getvalue())
        doc.save(cat / "content" / f"{pid}.pdf")
        books.append({"product_id": pid, "title": f"Sách {pid}"})
    (cat / "books.json").write_text(json.dumps({"books": books}), encoding="utf-8")
    ck = root / "interim/giao_trinh_text"
    ck.mkdir(parents=True)
    (ck / "abc.json").write_text(json.dumps({"pages": [{"method": "ocr"}, {"method": "text"},
                                                       {"method": "needs_ocr"}]}), encoding="utf-8")


@needs_font
def test_prepare_pages_dau_cuoi(tmp_path):
    """Chọn trang trên data root dựng: bộ B có trang ép 1248:150 (ảnh gốc), bộ A render cao bằng ảnh stbook, có đáp án."""
    _make_data_root(tmp_path)
    out = tmp_path / "bakeoff"
    sel = prepare_pages(tmp_path, out, n_a=4, n_b=4, min_books=2, scan_per_doc=2, max_per_doc=2,
                        quotas={"two_column": 1, "table": 0, "special": 1})
    pages = read_pages(out)
    b = [p for p in pages if p["set"] == "B"]
    a = [p for p in pages if p["set"] == "A"]
    assert {"1248", "999"} == set(sel["books_b"]) and len(b) == 4
    assert any(p["source"]["product_id"] == "1248" and p["source"]["page"] == 150 for p in b)
    assert sel["target_height"] == 90 and all(p["size"][1] == 90 for p in a)
    assert len(a) == 4 and sel["strata"]["two_column"] >= 1 and not sel["shortfall"]
    assert all((out / p["gt"]).read_text(encoding="utf-8") for p in a)
    assert all((out / p["image"]).exists() for p in pages)
    assert sel["corpus_pages"] == {"stbook": 190, "giao_trinh_ocr": 2, "giao_trinh_checkpoints": 1,
                                   "note": sel["corpus_pages"]["note"]}
    assert parse_forced(["1248:150,151", "1271:20"]) == {"1248": [150, 151], "1271": [20]}


def _fake_bakeoff(root: Path, n: int = 30) -> list[str]:
    """Thư mục so sánh giả: n trang bộ A (đáp án có ký tự đặc biệt; 10 trang đầu hai cột) và 2 trang bộ B."""
    (root / "gt").mkdir(parents=True)
    (root / "pages").mkdir()
    refs, lines = [], []
    for i in range(n):
        ref = f"Trang {i} có diện tích 3.000 km² và “trích dẫn” – {SENT_L} {SENT_R}"
        (root / "gt" / f"A{i}.txt").write_text(ref, encoding="utf-8")
        refs.append(ref)
        lines.append({"page_id": f"A{i}", "set": "A", "image": f"pages/A{i}.jpg", "gt": f"gt/A{i}.txt",
                      "flags": {"two_column": i < 10, "special": True}, "source": {"file": "x.pdf", "page": i}})
    for i in range(2):
        lines.append({"page_id": f"B{i}", "set": "B", "image": f"pages/B{i}.jpg", "gt": None, "flags": {},
                      "source": {"title": "Sách", "page": i}})
    (root / "pages.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in lines), encoding="utf-8")
    (root / "selection.json").write_text(json.dumps({"corpus_pages": {"stbook": 1_000_000, "giao_trinh_ocr": 0}}))
    return refs


def _write_run(root: Path, name: str, texts: dict[str, str], pps: float = 1.0, finish: str | None = "stop") -> None:
    """Ghi outputs.jsonl giả cho một engine, t_end cách đều 1/pps giây."""
    d = root / "runs" / name
    d.mkdir(parents=True)
    with open(d / "outputs.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps({"page_id": pid, "text": text, "raw": text, "finish_reason": finish, "error": None,
                                "session": "s1", "t_start": 1000 + (k - 1) / pps, "t_end": 1000 + k / pps}, ensure_ascii=False) + "\n" for k, (pid, text) in enumerate(texts.items()))


def test_score_va_quy_tac_chon(tmp_path):
    """
    baseline mất ký tự đặc biệt và dấu; good gần hoàn hảo; swap đảo hai câu ở trang hai cột (chỉ bị cảnh báo thứ tự đọc);
    loopy lặp ở 1 trang (bị loại vì tỷ lệ trang hỏng). Kết luận: good.
    """
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))] + ["B0", "B1"]
    full = refs + ["Sách quét trang một", "Sách quét trang hai"]
    _write_run(tmp_path, "baseline", {p: strip_diacritics(t).replace("²", "?").replace("“", '"').replace("”", '"')
                                      .replace("–", "-") for p, t in zip(ids, full)})
    _write_run(tmp_path, "good", dict(zip(ids, full)), pps=2.0)
    swapped = [t.replace(f"{SENT_L} {SENT_R}", f"{SENT_R} {SENT_L}") if i < 10 else t for i, t in enumerate(full)]
    _write_run(tmp_path, "swap", dict(zip(ids, swapped)), pps=5.0)
    loopy = list(full)
    loopy[20] = full[20] + " lặp lại mãi thôi" * 10
    _write_run(tmp_path, "loopy", dict(zip(ids, loopy)), pps=5.0)
    s = score_bakeoff(tmp_path, ["baseline", "good", "swap", "loopy"], vocab=frozenset({"sách", "quét", "trang"}),
                      gates=Gates(hour_budget=None))
    a = s["set_a"]
    assert a["good"]["cer"] == 0 and a["good"]["special_recall"] == 1.0
    # baseline đổi nháy cong / gạch dài thành ASCII (vẫn đúng theo lớp tương đương) nhưng mất ²
    assert a["baseline"]["special_recall"] == pytest.approx(0.75) and a["baseline"]["special_recall_strict"] == 0
    assert a["baseline"]["special_by_class"]["²"] == [0, 30] and a["baseline"]["special_by_class"]["–—"] == [30, 30]
    assert a["baseline"]["cer_nodiac"] < a["baseline"]["cer"]
    # cổng thứ tự đọc hai cột chỉ cảnh báo (O-16): swap không bị loại vì cổng này, nhưng CER cao hơn good nên không thắng
    assert a["swap"]["order_gap_two_column"] > 0.02 and s["gates"]["swap"]["checks"]["order_gap_two_column"]["status"] == "warn"
    assert s["gates"]["swap"]["passed_quality"]
    assert s["gates"]["loopy"]["checks"]["bad_rate"]["status"] == "fail"
    assert a["loopy"]["bad_by_reason"] == {"loop": 1}
    d = s["decision"]
    assert d["status"] == "winner" and d["winner"] == "good" and d["notes"]
    assert d["comparisons"]["good - baseline"]["ci95"][1] < 0
    assert s["set_b"]["good"]["unknown_syllable_rate"] == pytest.approx(2 / 8)
    rep = tmp_path / "report"
    # 2 trang bộ B + 10 trang hai cột + các trang CER thô cao nhất (bỏ trùng giữa engine)
    assert (rep / "report.html").read_text(encoding="utf-8").count("<details>") == 2 + 10 + len(s["raw_cer_examples"])
    assert "page_id" in (rep / "per_page.csv").read_text(encoding="utf-8").splitlines()[0]
    # giới hạn giờ chạy: 1e6 trang / (2 trang/s x 4 GPU) / 3600 ~ 34,7 giờ > 30 -> good trượt cổng tốc độ -> phương án C
    s = score_bakeoff(tmp_path, ["baseline", "good", "loopy"], gates=Gates(hour_budget=30))  # swap nhanh, bỏ ra để good là ứng viên duy nhất
    h = s["hours"]["good"]
    assert s["gates"]["good"]["corpus_hours"] == h["corpus_hours"] == pytest.approx(1e6 / (2.0 * 4) / 3600, rel=0.05)
    assert h["corpus_gpu_hours"] == pytest.approx(4 * h["corpus_hours"])
    assert h["corpus_hours_by_source"]["stbook"] == pytest.approx(h["corpus_hours"])
    assert h["bakeoff_pages"] == 32 and h["bakeoff_run_hours"] == pytest.approx(32 / 2.0 / 3600)
    assert s["decision"]["status"] == "option_c"
    rows = (tmp_path / "report/hours.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0].startswith("engine,bakeoff_pages,bakeoff_run_hours") and len(rows) == 4
    assert "Số giờ chạy" in (tmp_path / "report/report.html").read_text(encoding="utf-8")


def test_score_khi_khong_co_bo_a(tmp_path):
    """Chỉ có trang bộ B (lỗi gặp ở server: KeyError trong report.html): vẫn ra báo cáo, kết luận no_set_a."""
    _fake_bakeoff(tmp_path, n=0)
    _write_run(tmp_path, "baseline", {"B0": "Sách quét", "B1": "trang hai"})
    _write_run(tmp_path, "good", {"B0": "Sách quét", "B1": "trang hai"}, pps=2.0)
    s = score_bakeoff(tmp_path, ["baseline", "good"])
    assert s["decision"]["status"] == "no_set_a" and set(s["set_b"]) == {"baseline", "good"}
    assert "Bộ B" in (tmp_path / "report/report.html").read_text(encoding="utf-8")


def test_score_khi_engine_khong_co_ket_qua(tmp_path):
    """Mọi ứng viên lỗi khi dựng server (thư mục runs/ rỗng): kết luận no_outputs, không phải "giữ baseline"."""
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))]
    _write_run(tmp_path, "baseline", dict(zip(ids, refs)))
    (tmp_path / "runs" / "broken").mkdir(parents=True)
    s = score_bakeoff(tmp_path, ["baseline", "broken"])
    assert s["decision"]["status"] == "no_outputs" and "broken" in s["decision"]["reason"]
    _write_run(tmp_path, "good", dict(zip(ids, refs)))
    s = score_bakeoff(tmp_path, ["baseline", "broken", "good"])
    assert s["decision"]["status"] != "no_outputs" and any("broken" in n for n in s["decision"]["notes"])


def test_hoa_cer_chon_engine_nhanh_hon(tmp_path):
    """Hai ứng viên cùng sai đúng một ký tự mỗi trang (hiệu CER = 0, khoảng tin cậy chứa 0): chọn engine nhanh hơn."""
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))]
    _write_run(tmp_path, "baseline", {p: t[:-5] for p, t in zip(ids, refs)})
    _write_run(tmp_path, "slow", {p: t[:-1] for p, t in zip(ids, refs)}, pps=1.0)
    _write_run(tmp_path, "fast", {p: t[:-1] + "x" for p, t in zip(ids, refs)}, pps=3.0)
    d = score_bakeoff(tmp_path, ["baseline", "slow", "fast"])["decision"]
    assert d["winner"] == "fast" and d["tied_with"]


def test_trang_hong_va_cat_cut(tmp_path):
    """Lý do trang hỏng; finish_reason=length tính là cắt cụt; tốc độ bỏ trang khởi động."""
    sc = page_scores("", "abc")
    assert page_bad_reason(None, sc) == "no_output"
    assert page_bad_reason({"text": ""}, sc) == "empty"
    assert page_bad_reason({"text": "ab"}, page_scores("abcdef", "abc")) == "too_long"
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))]
    _write_run(tmp_path, "cut", dict(zip(ids, refs)), pps=4.0, finish="length")
    s = score_bakeoff(tmp_path, ["cut"])
    assert s["set_a"]["cut"]["trunc_rate"] == 1.0
    t = throughput(tmp_path / "runs/cut", warmup=5)
    assert t["pages"] == len(refs) - 5 and t["pages_per_s"] == pytest.approx(4.0) and not t["steady"]


def test_openai_engine_goi_api(tmp_path, monkeypatch):
    """Thân yêu cầu có ảnh base64 + text_prefix + lời nhắc, temperature 0; đọc nội dung, finish_reason, usage."""
    img = tmp_path / "p.jpg"
    Image.new("RGB", (10, 10)).save(img)
    sent = {}

    class Resp:
        """Phản hồi giả."""

        def raise_for_status(self):
            """Không lỗi."""

        def json(self):
            """Thân phản hồi chat completions."""
            return {"choices": [{"message": {"content": "Xin chào"}, "finish_reason": "length"}],
                    "usage": {"prompt_tokens": 7, "completion_tokens": 3}}

    cfg = {"type": "openai", "base_url": "http://x/v1", "model": "m", "served_name": "model", "prompt": "Đọc.",
           "text_prefix": "<img>", "max_tokens": 99, "output": "markdown"}
    e = eng.OpenAIEngine(cfg)
    monkeypatch.setattr(e.session, "post", lambda url, json, timeout: sent.update(url=url, body=json) or Resp())
    res = e.run(img)
    assert res == {"raw": "Xin chào", "finish_reason": "length", "prompt_tokens": 7, "completion_tokens": 3}
    body = sent["body"]
    assert sent["url"] == "http://x/v1/chat/completions" and body["model"] == "model" and body["temperature"] == 0
    content = body["messages"][0]["content"]
    assert content[0]["image_url"]["url"].startswith("data:image/jpeg;base64,") and content[1]["text"] == "<img>Đọc."


def test_run_engine_chay_tiep_va_ghi_loi(tmp_path, monkeypatch):
    """Trang lỗi ghi trường error và được làm lại ở lần chạy sau; trang đã xong không chạy lại."""
    _fake_bakeoff(tmp_path, n=3)
    calls = []

    class Flaky:
        """Engine giả: lần đầu lỗi ở trang A1."""

        def __init__(self, cfg):
            """Không nạp gì."""

        def run(self, path):
            """Trả tên file làm nội dung."""
            calls.append(path.stem)
            if path.stem == "A1" and calls.count("A1") == 1:
                raise RuntimeError("hết bộ nhớ")
            return {"raw": f"**{path.stem}**", "finish_reason": None}

    monkeypatch.setitem(eng.ENGINE_TYPES, "fake", Flaky)
    r = eng.run_engine(tmp_path, "f", {"type": "fake", "output": "markdown"})
    assert r["pages"] == 5 and r["errors"] == 1
    r = eng.run_engine(tmp_path, "f", {"type": "fake", "output": "markdown"})
    assert r["pages"] == 1 and r["errors"] == 0 and calls.count("A1") == 2
    outs = [json.loads(x) for x in (tmp_path / "runs/f/outputs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert outs[-1]["text"] == "A1" and outs[-1]["error"] is None
    sessions = json.loads((tmp_path / "runs/f/run_info.json").read_text(encoding="utf-8"))["sessions"]
    assert len(sessions) == 2 and all("ended" in x and "seconds" in x for x in sessions)
    with pytest.raises(ValueError):
        eng.run_engine(tmp_path, "g", {"type": "lạ"})


def test_bad_rate_tuong_doi_so_voi_baseline_va_gio_mem(tmp_path):
    """
    baseline có 3/30 trang hỏng (rỗng): ứng viên hỏng 3/30 qua cổng bad_rate (tương đối), hỏng 6/30 thì trượt. Giờ chạy
    cả kho vượt mức mềm chỉ cảnh báo (vẫn được chọn), vượt trần thì trượt cổng tốc độ.
    """
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))]

    def with_empty(n: int) -> dict[str, str]:
        """Đáp án đúng, n trang đầu để rỗng."""
        return {p: ("" if i < n else t) for i, (p, t) in enumerate(zip(ids, refs))}

    _write_run(tmp_path, "baseline", with_empty(3), pps=1.0)
    _write_run(tmp_path, "same", with_empty(3), pps=2.0)
    _write_run(tmp_path, "worse", with_empty(6), pps=2.0)
    s = score_bakeoff(tmp_path, ["baseline", "same", "worse"], gates=Gates(hour_budget=None, hour_soft=30))
    assert s["set_a"]["baseline"]["bad_by_reason"] == {"empty": 3}
    assert s["gates"]["same"]["checks"]["bad_rate"]["status"] == "pass"
    assert s["gates"]["same"]["checks"]["bad_rate"]["limit"] == pytest.approx(0.1 + 0.01)
    assert s["gates"]["worse"]["checks"]["bad_rate"]["status"] == "fail"
    # 1e6 trang / (2 trang/s x 4 GPU) / 3600 ~ 34,7 giờ: quá mức mềm 30, chưa quá trần 60
    assert s["gates"]["same"]["checks"]["corpus_hours"]["status"] == "warn"  # chưa đặt trần: chỉ cảnh báo mức mềm
    s = score_bakeoff(tmp_path, ["baseline", "same", "worse"], gates=Gates(special_recall_min=0.5, hour_budget=60, hour_soft=30))
    assert s["gates"]["same"]["checks"]["corpus_hours"]["status"] == "warn"
    assert s["gates"]["same"]["passed_speed"] and s["decision"]["winner"] == "same"
    assert any("mức mềm" in n for n in s["decision"]["notes"])
    s = score_bakeoff(tmp_path, ["baseline", "same", "worse"], gates=Gates(special_recall_min=0.5, hour_budget=20, hour_soft=10))
    assert s["gates"]["same"]["checks"]["corpus_hours"]["status"] == "fail" and s["decision"]["status"] == "option_c"


def test_trang_cer_cao_nhat_va_bao_cao(tmp_path):
    """Danh sách trang CER cao nhất giảm dần, có trong summary.json và report.html cùng bảng lý do hỏng / recall theo lớp."""
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))]
    texts = {p: t for p, t in zip(ids, refs)}
    texts["A7"] = "sai hoàn toàn"
    texts["A3"] = refs[3][:-30]
    _write_run(tmp_path, "baseline", texts)
    s = score_bakeoff(tmp_path, ["baseline"])
    w = s["worst_pages"]["baseline"]
    assert len(w) == 10 and w[0]["page_id"] == "A7" and w[1]["page_id"] == "A3"
    assert [x["cer"] for x in w] == sorted((x["cer"] for x in w), reverse=True)
    html = (tmp_path / "report/report.html").read_text(encoding="utf-8")
    assert "trang CER cao nhất" in html and "Trang hỏng theo lý do" in html and "Recall ký tự đặc biệt theo lớp" in html


def test_so_trang_nghi_la_so_trang_lan_vao():
    """Hai dòng số hoặc một dòng số giữa trang là nghi; một số trang ở cuối thì không; trang bảng bỏ qua."""
    body = [f"Dòng nội dung {i}" for i in range(10)]
    assert number_line_suspects([*body, "962"], False) == ([], [])
    idx, why = number_line_suspects([*body[:5], "962", *body[5:]], False)
    assert idx == [5] and why == ["number_mid_page"]
    idx, why = number_line_suspects(["12", *body, "13"], False)
    assert idx == [0, 11] and why == ["two_number_lines"]
    assert number_line_suspects(["1", "2", "3"], True) == ([], [])


def test_chan_doan_dap_an(tmp_path):
    """
    Đáp án có tiêu đề + số trang mà mọi engine bỏ, một trang ngang (trang đôi) và một trang mọi engine đều sai: chẩn đoán
    bắt đủ ba loại, CER sau khi sửa đáp án thấp hơn nguyên đáp án.
    """
    (tmp_path / "gt").mkdir()
    body = " ".join(f"{SENT_L} {SENT_R}" for _ in range(2))
    gts = {"A0": f"CHƯƠNG BA KINH TẾ VĨ MÔ\n{body}\n962", "A1": body, "A2": body, "A3": "nội dung hoàn toàn khác " * 20}
    pages = []
    for pid, gt in gts.items():
        (tmp_path / "gt" / f"{pid}.txt").write_text(gt, encoding="utf-8")
        pages.append({"page_id": pid, "set": "A", "image": f"pages/{pid}.jpg", "gt": f"gt/{pid}.txt", "flags": {},
                      "size": [1400, 900] if pid == "A1" else [600, 900], "source": {"file": "x.pdf", "page": 1}})
    (tmp_path / "pages.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in pages), encoding="utf-8")
    ok = {"A0": body, "A1": body, "A2": body, "A3": "chữ khác hẳn không liên quan gì " * 20}
    _write_run(tmp_path, "e1", ok)
    _write_run(tmp_path, "e2", ok)
    r = diagnose_gt(tmp_path)
    assert r["pages"] == 4 and r["reasons"]["landscape"] == 1
    assert r["reasons"]["edge_lines_dropped_by_engines"] >= 1 and r["trimmed_lines"] >= 2
    assert r["cer"]["e1"]["trimmed"] < r["cer"]["e1"]["without_landscape"]  # cùng tập trang, chỉ khác đáp án
    assert [h["page_id"] for h in r["hard_pages"]] == ["A3"]
    assert r["ground_truth_share"] > 0
    csv_text = (tmp_path / "report/gt_diag.csv").read_text(encoding="utf-8")
    assert "CHƯƠNG BA KINH TẾ VĨ MÔ" in csv_text and (tmp_path / "report/gt_diag.json").exists()


def test_dau_ba_cham_gop_voi_ellipsis_theo_day():
    """O-14 (b): "…" đúng nếu engine ra "…" hoặc dãy >= 3 dấu chấm; đếm theo dãy; dãy chấm vốn có trong đáp án bị trừ."""
    ref = "Mục lục Chương 1 …………… 5 và Chương 2 …… 9, vân vân… hết"
    assert ellipsis_runs("Mục lục Chương 1 ........ 5 và Chương 2 ... 9, vân vân... hết", ref) == (3, 3)
    assert ellipsis_runs("Mục lục Chương 1 … 5 và Chương 2 … 9, vân vân… hết", ref) == (3, 3)
    assert ellipsis_runs("Chương 1 5 và Chương 2 9, vân vân hết", ref) == (3, 0)  # engine bỏ hết
    assert ellipsis_runs("Chương 1 .. 5 và 2 .. 9 vân vân. hết", ref) == (3, 0)  # chỉ 1-2 dấu chấm không phải dấu ba chấm
    # dãy chấm vốn có trong đáp án không bù vào chỗ "…" mất
    assert ellipsis_runs("a ... b", "a ... b … c") == (1, 0)
    assert ellipsis_runs("a ... b ...", "a ... b … c") == (1, 1)
    assert ellipsis_runs("x", "không có") == (0, 0)
    s = page_scores("Mục 1 ........ 5", "Mục 1 …………… 5")
    assert s["special_ref"] == {"…": 1} and s["special_hit"] == {"…": 1}
    assert s["special_hit_strict"] == {"…": 0}  # bản chính xác từng ký tự không đổi


def test_cer_chan_tran_moi_trang(tmp_path):
    """
    O-14 (a): một trang vòng lặp (đầu ra dài gấp 20 lần đáp án) không được kéo CER gộp quá 1 trang đầy lỗi; cer_raw vẫn
    giữ số thô; số trang CER thô > 100% và trang vòng lặp được đếm.
    """
    assert capped_dist({"char_dist": 500, "ref_chars": 100}) == 100 and capped_dist({"char_dist": 7, "ref_chars": 100}) == 7
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))]
    texts = dict(zip(ids, refs))
    texts["A4"] = refs[4] + " lặp lại mãi thôi" * 100
    _write_run(tmp_path, "baseline", dict(zip(ids, refs)))
    _write_run(tmp_path, "loopy", texts, pps=2.0)
    m = score_bakeoff(tmp_path, ["baseline", "loopy"])["set_a"]["loopy"]
    ref_chars = sum(len(r) for r in refs)
    assert m["cer"] <= len(refs[4]) / ref_chars + 1e-9  # tối đa một trang sai hoàn toàn
    assert m["cer_raw"] > 5 * m["cer"]
    assert m["pages_cer_raw_over_100"] == 1 and m["pages_loop"] == 1 and m["cer_rank"] == m["cer"]
    assert "cer_capped" in (tmp_path / "report/per_page.csv").read_text(encoding="utf-8").splitlines()[0]


def test_xep_hang_tren_trang_doc(tmp_path):
    """
    O-14 (c): trang ngang (slide) không tính vào xếp hạng; engine tệ ở trang ngang nhưng tốt ở trang dọc vẫn qua cổng
    cer_vs_baseline. CER toàn bộ và theo hướng vẫn được báo, kèm số trang dọc / hai cột dọc.
    """
    assert is_landscape([1600, 900]) and not is_landscape([600, 900]) and not is_landscape(None) and not is_landscape([1000, 0])
    refs = _fake_bakeoff(tmp_path)
    rows = [json.loads(ln) for ln in (tmp_path / "pages.jsonl").read_text(encoding="utf-8").splitlines()]
    for r in rows:
        if r["set"] == "A":
            r["size"] = [1600, 900] if int(r["page_id"][1:]) >= 20 else [600, 900]  # A20..A29 là slide
    (tmp_path / "pages.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    ids = [f"A{i}" for i in range(len(refs))]
    _write_run(tmp_path, "baseline", {p: ("" if i >= 20 else t[:-10]) for i, (p, t) in enumerate(zip(ids, refs))})
    _write_run(tmp_path, "slide_bad", {p: ("sai hoàn toàn" if i >= 20 else t) for i, (p, t) in enumerate(zip(ids, refs))}, pps=2.0)
    s = score_bakeoff(tmp_path, ["baseline", "slide_bad"])
    m = s["set_a"]["slide_bad"]
    assert (m["pages_portrait"], m["pages_landscape"], m["rank_pages"], m["rank_scope"]) == (20, 10, 20, "portrait")
    assert m["pages_two_column_portrait"] == 10
    assert m["cer_rank"] == m["cer_portrait"] == 0 and m["cer_landscape"] > 0.5 and m["cer"] > 0
    assert s["gates"]["slide_bad"]["checks"]["cer_vs_baseline"]["status"] == "pass"
    html = (tmp_path / "report/report.html").read_text(encoding="utf-8")
    assert "CER theo hướng trang" in html and "20 trang" in html


def test_trang_cer_tho_cao_nhat_dat_canh_nhau(tmp_path):
    """O-14 (d): mỗi engine đưa 3 trang CER thô cao nhất vào báo cáo cạnh nhau; trang trùng giữa engine chỉ xuất hiện một lần."""
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))]
    a, b = dict(zip(ids, refs)), dict(zip(ids, refs))
    for k, pid in enumerate(["A1", "A2", "A3"]):  # engine a sai nặng ở A1..A3
        a[pid] = refs[int(pid[1:])] + " lặp" * (50 * (3 - k))
    for k, pid in enumerate(["A2", "A8", "A9"]):  # engine b sai nặng ở A2, A8, A9 (A2 trùng với a)
        b[pid] = refs[int(pid[1:])] + " lặp" * (50 * (3 - k))
    _write_run(tmp_path, "a", a)
    _write_run(tmp_path, "b", b, pps=2.0)
    s = score_bakeoff(tmp_path, ["a", "b"])
    ex = {x["page_id"]: x for x in s["raw_cer_examples"]}
    assert set(ex) == {"A1", "A2", "A3", "A8", "A9"} and ex["A2"]["engines"] == ["a", "b"]
    assert ex["A1"]["cer_raw"]["a"] > ex["A1"]["cer_raw"]["b"] == 0
    html = (tmp_path / "report/report.html").read_text(encoding="utf-8")
    assert "trang CER thô cao nhất mỗi engine" in html and html.count("top của") == 5


def test_tach_bad_rate_loi_cung_va_lech_do_dai(tmp_path):
    """
    O-16: bad_rate chỉ tính lỗi cứng (rỗng / lặp / thiếu đầu ra); too_long chỉ báo (engine đọc cả chữ trong hình mà đáp án
    không có) nên không loại; too_short (bỏ sót chữ) là cổng riêng tương đối với baseline.
    """
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))]
    _write_run(tmp_path, "baseline", dict(zip(ids, refs)), pps=1.0)
    longer = {p: (t + " chữ nằm trong hình mà lớp chữ của PDF không có" * 2 if i < 12 else t) for i, (p, t) in enumerate(zip(ids, refs))}
    _write_run(tmp_path, "long", longer, pps=2.0)
    shorter = {p: (t[: len(t) // 2] if i < 12 else t) for i, (p, t) in enumerate(zip(ids, refs))}
    _write_run(tmp_path, "short", shorter, pps=2.0)
    s = score_bakeoff(tmp_path, ["baseline", "long", "short"], gates=Gates(special_recall_min=0.0, hour_budget=None, hour_soft=None))
    a = s["set_a"]
    assert a["long"]["bad_by_reason"] == {"too_long": 12} and a["long"]["bad_rate"] == 0 and a["long"]["long_rate"] == pytest.approx(0.4)
    assert a["long"]["bad_rate_all"] == pytest.approx(0.4)
    c = s["gates"]["long"]["checks"]
    assert c["bad_rate"]["status"] == "pass" and c["too_long_rate"]["status"] == "warn" and c["too_short_rate"]["status"] == "pass"
    c = s["gates"]["short"]["checks"]
    assert c["too_short_rate"]["status"] == "fail" and c["bad_rate"]["status"] == "pass" and not s["gates"]["short"]["passed_quality"]


def test_text_suy_lai_tu_raw_bang_adapter_hien_hanh(tmp_path):
    """
    O-16: score đọc lại "text" từ "raw" bằng adapter hiện hành (theo run_info.json), nên sửa adapter không cần chạy lại engine;
    thẻ HTML bị escape cũng được bỏ; "a < b" trong toán không bị coi là thẻ.
    """
    from vi_corpus.ocr_bakeoff.perplexity import latest_outputs

    assert to_plain("X&lt;sup&gt;(n)&lt;/sup&gt;&lt;sub&gt;Δ&lt;/sub&gt; và km&lt;sup&gt;2&lt;/sup&gt;; a &lt; b", "markdown") == "X(n)Δ và km²; a < b"
    run = tmp_path / "runs" / "e"
    run.mkdir(parents=True)
    (run / "run_info.json").write_text(json.dumps({"config": {"output": "markdown"}}), encoding="utf-8")
    old = {"page_id": "A0", "raw": "**đậm** X<sup>(n)</sup>", "text": "**đậm** X<sup>(n)</sup>", "error": None}
    (run / "outputs.jsonl").write_text(json.dumps(old, ensure_ascii=False) + "\n", encoding="utf-8")
    assert latest_outputs(run)["A0"]["text"] == "đậm X(n)"
    (run / "run_info.json").unlink()  # không biết định dạng: giữ text đã lưu
    assert latest_outputs(run)["A0"]["text"] == "**đậm** X<sup>(n)</sup>"


def test_bien_the_qwen3vl_8b_trong_cau_hinh(tmp_path):
    """O-16: ba biến thể có cổng server riêng, max_tokens 4096; repetition_penalty đi vào thân yêu cầu; cấu hình gốc không đổi."""
    cfgs = eng.load_engines()
    base = cfgs["qwen3vl_8b"]
    ports = {cfgs[n]["base_url"] for n in ("qwen3vl_8b", "qwen3vl_8b_mt4k", "qwen3vl_8b_rp105", "qwen3vl_8b_rp110")}
    assert len(ports) == 4 and base["max_tokens"] == 8192 and "extra_body" not in base
    for n, pen in (("qwen3vl_8b_mt4k", None), ("qwen3vl_8b_rp105", 1.05), ("qwen3vl_8b_rp110", 1.10)):
        c = cfgs[n]
        assert c["max_tokens"] == 4096 and c["prompt"] == base["prompt"] and c["model"] == base["model"]
        assert c["serve"][c["serve"].index("--port") + 1] in c["base_url"]
        img = tmp_path / "p.jpg"
        Image.new("RGB", (8, 8)).save(img)
        body = eng.OpenAIEngine(c).payload(img)
        assert body.get("repetition_penalty") == pen and body["max_tokens"] == 4096 and body["temperature"] == 0


def test_to_plain_bo_anh_nhung_base64():
    """O-17: dữ liệu base64 của ảnh VLM nhúng (kể cả thẻ <img> bị cắt cụt, dãy base64 trần) bị bỏ; chữ và đường dẫn ảnh thường giữ."""
    blob = "iVBORw0KGgoAAAANSUhEUgAAAGQAAAAmCAYAAABwU0q" + "IyMj" * 100
    assert to_plain(f'ĐẠI HỌC\n<img src="data:image/png;base64,{blob}', "markdown") == "ĐẠI HỌC"
    assert to_plain(f'a <img src="data:image/png;base64,{blob}"> b', "markdown") == "a  b"
    assert to_plain("Hết\n\n" + "mZmZ" * 120, "markdown") == "Hết"
    assert to_plain('Có ảnh <img src="a.png"> rồi chữ; https://x.vn/abc', "markdown") == "Có ảnh  rồi chữ; https://x.vn/abc"
    assert to_plain(f'<img src="data:image/png;base64,{blob}', "markdown") == ""  # cả trang là ảnh: rỗng, tính là lỗi cứng


def test_bien_the_co_chuoi_dung(tmp_path):
    """O-17: biến thể *_stop gửi `stop` (và repetition_penalty nếu có), cổng server riêng, max_tokens 4096."""
    cfgs = eng.load_engines()
    base = cfgs["qwen3vl_8b"]
    names = ("qwen3vl_8b_stop", "qwen3vl_8b_stop_rp105", "qwen3vl_8b_stop_rp110")
    allports = {c["base_url"] for c in cfgs.values() if c.get("base_url")}
    assert len({cfgs[n]["base_url"] for n in names}) == 3 and all(cfgs[n]["base_url"] in allports for n in names)
    assert len(allports) == len([c for c in cfgs.values() if c.get("base_url")])  # không trùng cổng giữa mọi engine
    img = tmp_path / "p.jpg"
    Image.new("RGB", (8, 8)).save(img)
    for n, pen in zip(names, (None, 1.05, 1.10)):
        body = eng.OpenAIEngine(cfgs[n]).payload(img)
        assert body["stop"] == ["<img", "data:image", "!["] and body.get("repetition_penalty") == pen
        assert body["max_tokens"] == 4096 and cfgs[n]["prompt"] == base["prompt"]


def test_bo_kiem_trang_bat_loi_hong_han_khong_bao_nham_trang_tot():
    """O-18: mỗi kiểu hỏng hẳn có mã lý do; trang thường, mục lục dấu chấm dẫn, bảng số lặp hợp lệ không bị báo."""
    from vi_corpus.ocr_bakeoff.guard import guard_page, repeat_stats

    good = ("Người dân miền núi trồng chè trên những sườn đồi thoai thoải quanh năm. " * 30).strip()
    assert guard_page({"raw": good, "text": good, "finish_reason": "stop"}, 4096) == []
    assert guard_page({"raw": good, "text": good, "finish_reason": "length"}) == ["length"]
    assert guard_page({"raw": good, "text": good, "finish_reason": "stop", "completion_tokens": 4096}, 4096) == ["length"]
    assert guard_page({"raw": "", "text": "", "finish_reason": "stop"}) == ["empty"]
    assert guard_page({"error": "timeout"}) == ["error"]
    img = good + ' <img src="data:image/png;base64,' + "iVBOR" * 50
    assert guard_page({"raw": img, "text": good, "finish_reason": "stop"}) == ["embedded_image"]
    meta = "The user wants me to transcribe the text on the image exactly as printed. " + good
    assert guard_page({"raw": meta, "text": meta, "finish_reason": "stop"}) == ["english_meta"]
    assert guard_page({"raw": good, "text": "I need to read the page. " + good}) == ["english_meta"]
    # sách tiếng Anh thật không bị báo chỉ vì mở đầu bằng "The user ..." thông thường
    en = "The user interface of the system is described in Chapter 2. " + good
    assert guard_page({"raw": en, "text": en, "finish_reason": "stop"}) == []
    dots = "Đọc đúng phần đầu\n" + " . " * 400
    assert guard_page({"raw": dots, "text": dots, "finish_reason": "stop"}) == ["loop"]
    run = "Đồng bộ ký tự\n" + "." * 5000
    assert guard_page({"raw": run, "text": run, "finish_reason": "stop"}) == ["loop"]
    long_text = ("Câu thường không lặp số " + "x".join(str(i) for i in range(2500))) * 2
    assert "too_long" in guard_page({"raw": long_text, "text": long_text, "finish_reason": "stop"})
    # mục lục: nhiều dòng dấu chấm dẫn, mỗi dòng ngắn, chỉ phủ phần nhỏ trang
    toc = "\n".join(f"Chương {i}. Nội dung thứ {i} của sách " + "." * 40 + f" {i * 7}" for i in range(1, 25)) + "\n" + good
    assert guard_page({"raw": toc, "text": toc, "finish_reason": "stop"}) == []
    # bảng số lặp hợp lệ
    table = "\n".join(["Hệ số\n0.25\n0.25\n0.25\n0.25\n0.25"] * 6) + "\n" + good
    assert guard_page({"raw": table, "text": table, "finish_reason": "stop"}) == []
    assert repeat_stats("") == (0.0, 0) and repeat_stats(good)[0] < 0.05


def test_do_bo_kiem_tren_dau_ra_gia(tmp_path):
    """O-18: eval_guard đếm trang hỏng bắt được / bỏ sót và trang tốt báo nhầm trên bộ trang dựng sẵn."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("eval_guard", Path(__file__).parents[1] / "scripts/ocr_bakeoff/eval_guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))] + ["B0", "B1"]
    full = refs + ["Sách quét trang một", "Sách quét trang hai"]
    texts = dict(zip(ids, full))
    texts["A2"] = refs[2][:60] + " . " * 300          # lặp: hỏng và bị báo
    texts["A3"] = "chữ khác hẳn " * 40                  # hỏng nhưng không dấu hiệu (đọc sai): bị bỏ sót
    texts["A4"] = refs[4] + " ."                        # tốt
    _write_run(tmp_path, "qwen3vl_8b_x", texts)
    r = mod.evaluate(tmp_path, ["qwen3vl_8b_x"], 0.5, 0.3)["qwen3vl_8b_x"]
    assert r["bad_pages"] == 2 and r["caught"] == 1 and [m["page_id"] for m in r["missed"]] == ["A3"]
    assert r["good_pages"] == 28 and r["false_alarms"] == 0 and r["set_b_flagged"] == 0


def test_mo_phong_chuoi_engine_va_bang_trang_bo_sot(tmp_path):
    """
    O-19: engine chính lặp ở 2 trang và đọc sai (khó) ở 1 trang; engine chạy lại sửa được 2 trang lặp; engine cuối (baseline)
    nhận bất kể. Chuỗi có CER thấp hơn engine đầu một mình, 0 trang còn bị báo; trang sai mà không dấu hiệu nào vào bảng bỏ sót.
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location("eval_guard", Path(__file__).parents[1] / "scripts/ocr_bakeoff/eval_guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    refs = _fake_bakeoff(tmp_path)
    ids = [f"A{i}" for i in range(len(refs))]
    first = dict(zip(ids, refs))
    first["A2"] = refs[2][:60] + " . " * 300
    first["A5"] = refs[5][:60] + " , " * 300
    first["A7"] = "chữ khác hẳn " * 40                       # sai mà không dấu hiệu: không ai sửa được
    retry = dict(zip(ids, refs))
    retry["A7"] = "chữ khác hẳn " * 40
    base = {p: t[:-5] for p, t in zip(ids, refs)}
    for name, texts in (("a_first", first), ("b_retry", retry), ("baseline", base)):
        _write_run(tmp_path, name, texts)
    sim = mod.simulate_cascade(tmp_path, ["a_first", "b_retry", "baseline"])
    assert sim["pages_by_tier"] == {"a_first": 28, "b_retry": 2, "baseline": 0}
    assert sim["cascade"]["cer_all"] < sim["first_only"]["cer_all"] and sim["first_only"]["flagged"] == 2
    assert sim["cascade"]["flagged"] == 0 and sim["cascade"]["missing"] == 0
    res = mod.evaluate(tmp_path, ["a_first", "b_retry"], 0.5, 0.3)
    path = mod.write_missed_html(tmp_path, ["a_first", "b_retry"], res, 5)
    text = path.read_text(encoding="utf-8")
    assert "A7" in text and "A2" not in text and text.count("<details") == 1


def test_guard_coi_loi_bao_trang_trang_tieng_anh_la_rong():
    """GB-16: Qwen3.5-9B viết "The image provided is completely blank ..." cho trang trắng; bộ kiểm coi như trang rỗng."""
    from vi_corpus.ocr_bakeoff.guard import guard_page

    notes = [
        "The image provided is completely blank. There is no visible text, content, or any other elements to transcribe. "
        "Therefore, the transcription is:\n\n\nNo content found.",
        "The image provided is completely blank, with no visible text, graphics, or any other content. Therefore, there is "
        "nothing to transcribe.\n\nIf you intended to upload a different image containing text, please re-upload it, and I "
        "will be happy to assist you.",
        "[No content found]",
        "(no content)",
    ]
    for t in notes:
        assert guard_page({"raw": t, "text": t, "finish_reason": "stop"}) == ["empty"], t
    # Chữ thật nhắc tới "blank" hay "no content" không bị coi là rỗng
    for t in ["Trang này để trống có chủ ý.", "No content found in the database means the query returned nothing. " * 10,
              "The image is blank in the middle but the caption reads: Hình 1-4 Data view"]:
        assert "empty" not in guard_page({"raw": t, "text": t, "finish_reason": "stop"}), t
