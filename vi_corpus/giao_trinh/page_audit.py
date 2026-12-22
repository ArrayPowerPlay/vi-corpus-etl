"""
Kiểm tra trang OCR của giáo trình nhiều tầng (GB-20): tìm trang VLM đọc sai mà bộ chặn trang (vi_corpus.ocr_bakeoff.guard) để lọt.

Bối cảnh: sau khi thêm câu "viết công thức bằng LaTeX" vào prompt Qwen3.5 (GB-19), một phần trang bị đọc ở "chế độ công thức": dòng chữ thường bị bọc
`$$\\text{...}$$`, chữ giãn mất dấu `\\mathrm{t r e n ~ c o}`, hoặc cả trang dày chữ chỉ còn `$$\\frac{1}{\\sqrt{x}}$$`. Bộ chặn không bắt vì đầu ra không rỗng,
không lặp, không phải tiếng Anh. Module này đo từng trang `ocr_vlm` (mọi tầng, cả Qwen3-VL cũ) theo năm tầng:

1. Ảnh so với chữ (chỉ khi còn PDF gốc): đếm dòng chữ trên ảnh trang (chiếu ngang điểm tối, đoạn cao vừa cỡ dòng chữ) rồi chia số từ OCR cho số dòng.
   Đo thử trên mẫu: trang tốt trung vị ~11 từ / dòng, trang bị thay bằng công thức bịa ~0,05. Bắt mọi kiểu "thiếu chữ / bịa" kể cả kiểu chưa biết.
2. Cấu trúc LaTeX: khối `$$` chỉ chứa chữ thường (không có lệnh / ký hiệu toán), chữ giãn trong \\mathrm / \\text, trang ngắn giống hệt nhau lặp ở nhiều trang.
3. Chất lượng chữ tiếng Việt: tín hiệu chữ hỏng sẵn có của giáo trình (garbled.page_signals, GIAO_TRINH_THRESHOLDS) đo trên phần văn xuôi đã bỏ công thức,
   cùng các lỗi của bộ chặn (lặp, lời bình tiếng Anh, lời báo trang trắng, quá dài).
4. So với cùng sách: trang mất dấu trong sách tiếng Việt, tỷ lệ LaTeX lệch hẳn trung vị sách, số từ / dòng ảnh thấp hẳn trung vị sách.
5. Mẫu duyệt bằng mắt (scripts/giao_trinh/audit_ocr_pages.py): ảnh trang cạnh chữ OCR để đo báo nhầm và bỏ sót, rồi chỉnh ngưỡng.

Mỗi lý do có mức "hard" (đủ chắc để OCR lại) hoặc "soft" (chỉ để duyệt). Ngưỡng là điểm khởi đầu, chưa kiểm chứng trên mẫu duyệt.
Chỉ đọc checkpoint và PDF gốc, chỉ CPU.
"""

from __future__ import annotations

import json
import re
import statistics
import unicodedata
from pathlib import Path

from vi_corpus.common.garbled import page_measures, signals_from_measures
from vi_corpus.giao_trinh.extract import GIAO_TRINH_THRESHOLDS
from vi_corpus.ocr_bakeoff.guard import guard_page, is_blank_note
from vi_corpus.ocr_bakeoff.latex_junk import TEXTWRAP_HARD_BLOCKS, TEXTWRAP_HARD_SHARE, plain_text, latex_measures, plain_words
from vi_corpus.pipeline.spans import strip_math_code

AUDIT_VERSION = "1"

# --- Tầng 1: ảnh so với chữ ---
RENDER_DPI = 100  # độ phân giải vẽ trang để đếm dòng; 50 dpi làm dính dòng ở sách khổ nhỏ (đếm ra 0 dòng)
DARK_MAX, DARK_BELOW_MEDIAN = 128, 40  # điểm tối: xám < min(128, trung vị trang - 40) (trang scan nền xám)
ROW_DARK_MIN, ROW_DARK_REL = 0.01, 0.2  # hàng có mực: tỷ lệ điểm tối >= max(0,01; 0,2 x phân vị 95 của các hàng)
LINE_MIN_PX, LINE_MAX_PX = 4, 40  # đoạn hàng có mực cao trong khoảng này (ở 100 dpi) mới tính là một dòng chữ (cao hơn = hình / bảng tô)
IMG_LINES_MIN = 8  # trang có ít hơn ngần này dòng chữ thì không kết luận tầng 1
WPL_HARD = 2.0  # số từ / dòng ảnh dưới mức này = thiếu chữ (mẫu: trang tốt p10 7,5, trang bịa p90 0,07)
WPL_DOC_SOFT = 0.4  # số từ / dòng ảnh < tỷ lệ này x trung vị sách = nghi thiếu một phần trang

# --- Tầng 2: cấu trúc LaTeX ---
_VI_LETTER = re.compile(r"[\u00c0-\u1ef9]")
DUP_SHORT_MAX_CHARS = 200  # trang ngắn (< ngần này ký tự) giống hệt nhau ...
DUP_SHORT_MIN_PAGES = 3  # ... xuất hiện ở >= ngần này trang của cùng tài liệu = bịa lặp (vd "$$\frac{1}{2}$$")

# --- Tầng 3, 4: chất lượng chữ, so với sách ---
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)  # từ hoặc số: dùng cho tầng 1 để trang bảng số không bị coi là thiếu chữ
ACCENT_DOC_MIN = 0.25  # sách được coi là tiếng Việt khi trung vị tỷ lệ từ có dấu của trang >= mức này
ACCENT_PAGE_MAX = 0.05  # trang trong sách tiếng Việt có tỷ lệ từ có dấu < mức này (và >= ACCENT_MIN_WORDS từ) = mất dấu
ACCENT_MIN_WORDS = 50
LATEX_PAGE_MIN = 0.3  # tỷ lệ ký tự trong công thức của trang >= mức này ...
LATEX_DOC_MAX = 0.05  # ... trong khi trung vị sách < mức này = LaTeX lệch sách (soft)
GUARD_SKIP = {"length", "empty"}  # bộ chặn: không có finish_reason / completion_tokens trong checkpoint; trang rỗng không nằm trong status ok

# chu_hong là soft (GB-20, duyệt mẫu): trên đầu ra VLM các tín hiệu lớp chữ (oov / unknown / script / nodiac / hyphen) gần như toàn bắt tên phiên âm,
# danh mục thuốc, chữ Hy Lạp, sách in không dấu hoặc tiêu đề in hỏng: OCR đã chép đúng ảnh, OCR lại không đổi được gì.
# it_chu_so_voi_sach là hard (GB-20, duyệt mẫu): bắt được trang OCR dừng giữa chừng (mất nửa sau trang chữ dày), lẫn trang hình vẽ (OCR lại vô hại).
# latex_lech_sach là soft: mẫu gần như toàn trang toán / điện tử có công thức thật.
HARD = {"thieu_chu", "cong_thuc_bia", "boc_chu_latex", "chu_gian", "trang_ngan_lap", "mat_dau", "bo_chan", "it_chu_so_voi_sach"}
SOFT = {"latex_lech_sach", "chu_hong"}


def accent_share(words: list[str]) -> float:
    """Tỷ lệ từ có chữ cái Latinh có dấu (À..ỹ) trong các từ; 0 nếu không có từ."""
    return sum(bool(_VI_LETTER.search(w)) for w in words) / len(words) if words else 0.0


def text_measures(text: str, vocab: frozenset[str] | None) -> dict:
    """
    Số đo chữ của một trang OCR: số ký tự, số từ, tỷ lệ từ có dấu, các tín hiệu chữ hỏng (trên văn xuôi đã bỏ công thức) và lý do bộ chặn.

    Args:
        text:  Chữ OCR của trang.
        vocab: Tập âm tiết (syllables.json) cho tín hiệu unknown / oov; None thì bỏ hai tín hiệu này.
    """
    words = plain_words(text)
    prose = strip_math_code(text)
    garbled = signals_from_measures(page_measures(prose, vocab), GIAO_TRINH_THRESHOLDS) if prose.strip() else []
    guard = [r for r in guard_page({"text": text, "raw": text}) if r not in GUARD_SKIP]
    if is_blank_note(text):
        guard.append("blank_note")
    m = {"chars": len(text), "words": len(words), "tokens": len(TOKEN.findall(plain_text(text))), "accent": accent_share(words), "garbled": garbled, "guard": guard}
    m.update(latex_measures(text))
    return m


def image_lines(page) -> tuple[int, float] | None:
    """
    Đếm dòng chữ trên ảnh một trang PDF (pymupdf.Page): vẽ xám RENDER_DPI, cắt lề, ngưỡng điểm tối theo trung vị trang, chiếu ngang, đếm đoạn hàng có mực cao LINE_MIN_PX..LINE_MAX_PX.

    Returns:
        (số dòng chữ, tỷ lệ điểm tối của vùng giữa); None nếu không vẽ được.
    """
    import numpy as np
    import pymupdf

    try:
        pix = page.get_pixmap(dpi=RENDER_DPI, colorspace=pymupdf.csGRAY)
    except Exception:  # noqa: BLE001 - trang hỏng: không kết luận tầng 1
        return None
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
    h, w = a.shape
    a = a[int(h * 0.03):int(h * 0.97), int(w * 0.05):int(w * 0.95)]
    if a.size == 0:
        return None
    thr = min(DARK_MAX, float(np.percentile(a, 50)) - DARK_BELOW_MEDIAN)
    ink = a < thr
    prof = ink.mean(axis=1)
    dark = prof >= max(ROW_DARK_MIN, ROW_DARK_REL * float(np.percentile(prof, 95)))
    lines = run = 0
    for v in list(dark) + [False]:
        if v:
            run += 1
        else:
            if LINE_MIN_PX <= run <= LINE_MAX_PX:
                lines += 1
            run = 0
    return lines, float(ink.mean())


def page_reasons(m: dict, doc: dict) -> list[str]:
    """
    Các lý do (mã trong HARD / SOFT) của một trang từ số đo trang `m` và số đo cả tài liệu `doc` (doc_stats).

    m có thêm "img_lines" (None nếu không có PDF gốc) và "dup_short" (trang ngắn giống hệt lặp trong tài liệu).
    """
    r = []
    il = m.get("img_lines")
    wpl = m["tokens"] / il if il and il >= IMG_LINES_MIN else None
    if wpl is not None and wpl < WPL_HARD:
        r.append("thieu_chu")
    if m["fake"]:
        r.append("cong_thuc_bia")
    if m["n_textwrap"] >= TEXTWRAP_HARD_BLOCKS or (m["n_textwrap"] and m["textwrap_share"] >= TEXTWRAP_HARD_SHARE):
        r.append("boc_chu_latex")
    if m["spaced"] or "spaced" in m["garbled"]:
        r.append("chu_gian")
    if m.get("dup_short"):
        r.append("trang_ngan_lap")
    if doc["accent_median"] >= ACCENT_DOC_MIN and m["words"] >= ACCENT_MIN_WORDS and m["accent"] < ACCENT_PAGE_MAX:
        r.append("mat_dau")
    if [s for s in m["garbled"] if s != "spaced"]:
        r.append("chu_hong")
    if m["guard"]:
        r.append("bo_chan")
    if wpl is not None and wpl >= WPL_HARD and doc["wpl_median"] and wpl < WPL_DOC_SOFT * doc["wpl_median"]:
        r.append("it_chu_so_voi_sach")
    if m["latex_share"] >= LATEX_PAGE_MIN and doc["latex_median"] < LATEX_DOC_MAX and m["words"] >= 10:
        r.append("latex_lech_sach")
    return r


def doc_stats(pages: list[dict]) -> dict:
    """Trung vị cả tài liệu (trên mọi trang OCR ok có >= 30 từ): tỷ lệ từ có dấu, tỷ lệ LaTeX, số từ / dòng ảnh."""
    full = [p for p in pages if p["words"] >= 30]
    med = lambda xs: statistics.median(xs) if xs else 0.0  # noqa: E731
    wpl = [p["tokens"] / p["img_lines"] for p in full if p.get("img_lines") and p["img_lines"] >= IMG_LINES_MIN]
    return {"accent_median": med([p["accent"] for p in full]), "latex_median": med([p["latex_share"] for p in full]),
            "wpl_median": med(wpl)}


def audit_checkpoint(ckpt_path: Path, vocab: frozenset[str] | None, lines: dict[int, tuple[int, float]] | None = None) -> list[dict]:
    """
    Kiểm tra mọi trang `ocr_vlm` có status ok của một checkpoint giáo trình.

    Args:
        ckpt_path: File interim/giao_trinh_text/<sha256>.json.
        vocab:     Tập âm tiết.
        lines:     {số trang: (số dòng chữ trên ảnh, tỷ lệ điểm tối)} đã đo từ PDF gốc (image_lines); None = không có PDF (bỏ tầng 1).

    Returns:
        Danh sách dòng (một dòng / trang) gồm sha256, đường dẫn, số trang, tầng OCR, số đo, `reasons`, `level` (hard / soft / ok), `has_raw`.
    """
    d = json.loads(Path(ckpt_path).read_text(encoding="utf-8"))
    rel = (d.get("paths") or [""])[0]
    idx = [i for i, p in enumerate(d.get("pages") or []) if p.get("method") == "ocr_vlm" and p.get("status") == "ok"]
    rows = []
    for i in idx:
        text = d["pages"][i].get("text") or ""
        m = text_measures(text, vocab)
        il = lines.get(i) if lines is not None else None
        m["img_lines"], m["ink"] = (il if il else (None, None))
        m.update({"sha256": d["sha256"], "path": rel, "page": i, "tier": d["pages"][i].get("tier"), "has_raw": il is not None,
                  "_key": text.strip()})
        rows.append(m)
    counts: dict[str, int] = {}
    for m in rows:
        if 0 < len(m["_key"]) < DUP_SHORT_MAX_CHARS:
            counts[m["_key"]] = counts.get(m["_key"], 0) + 1
    for m in rows:
        m["dup_short"] = counts.get(m.pop("_key"), 0) >= DUP_SHORT_MIN_PAGES
    ds = doc_stats(rows)
    for m in rows:
        m["reasons"] = page_reasons(m, ds)
        m["level"] = "hard" if HARD & set(m["reasons"]) else ("soft" if m["reasons"] else "ok")
        m["doc_accent_median"], m["doc_latex_median"], m["doc_wpl_median"] = ds["accent_median"], ds["latex_median"], ds["wpl_median"]
    return rows
