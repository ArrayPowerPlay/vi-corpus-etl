"""
Đếm trước (CPU, chỉ đọc) số trang giáo trình mà ngưỡng GT-15 sẽ đưa thêm đi OCR GPU, khi chưa có GPU (GT-15).

GT-15 thêm hai tín hiệu vào bộ dò chữ hỏng của giáo trình (vi_corpus.common.garbled): "oov" (từ có dấu ngoài tập âm tiết trên trang tiếng Việt)
và "oddchar" (ký tự vùng riêng / rác font toán / chưa gán mã / U+FFFD). Chạy lại bước trích để áp dụng sẽ làm lại mọi checkpoint, nên ở đây không
trích lại mà dựng lại đầu vào của `plan_garbled` từ checkpoint g3 đang có:
- lớp chữ của từng trang PDF: `text` của trang `text` / `tcvn3`, `garbled_text` của trang đã đi OCR vì lớp chữ (lỗi font, scan bị lọt, OCR cả bài);
  trang scan và trang trắng là None, đúng như `layer` trong vi_corpus.common.pdf_text.extract_pdf;
- `plan_garbled` với ngưỡng cũ (GIAO_TRINH_THRESHOLDS_G3) phải cho lại đúng lý do đang ghi trong checkpoint: số trang lệch được báo (`mismatch`) để biết
  phép dựng lại có đáng tin không;
- `plan_garbled` với ngưỡng mới: trang nào đang là `text` / `tcvn3` mà nay có lý do là trang OCR thêm. Trang đã OCR (kể cả đổi lý do) lấy lại từ cache
  OCR theo trang nên không tốn GPU.
Chỉ PDF (bộ dò chữ hỏng chỉ chạy cho PDF). Kết quả ghi ở `<data-root>/processed/giao_trinh_extra_ocr/` (summary.json, pages.csv).
"""

import csv
import json
import logging
from collections import Counter
from functools import partial
from multiprocessing import Pool
from pathlib import Path

from vi_corpus.common.garbled import (GARBLED_REASONS, REASON_DOC, REASON_FORCED, REASON_HIDDEN_SCAN, REASON_PAGE, Thresholds, load_unaccented,
                                      load_vocab, page_measures, plan_garbled, signals_from_measures)
from vi_corpus.giao_trinh.extract import (GIAO_TRINH_THRESHOLDS, GIAO_TRINH_THRESHOLDS_G3, SYLLABLES_REL, TEXT_DIR, UNACCENTED_REL)

logger = logging.getLogger(__name__)

OUT_DIR = "processed/giao_trinh_extra_ocr"
LAYER_METHODS = ("text", "tcvn3", "vni")  # "vni": lớp chữ VNI đã đổi sang Unicode (GB-12)
LAYER_REASONS = GARBLED_REASONS | {REASON_HIDDEN_SCAN, REASON_FORCED}  # trang đi OCR mà vẫn có lớp chữ (garbled_text) trong checkpoint
PAGES_PER_SEC_4GPU = 0.85  # tốc độ đo được ở lượt OCR GPU của giáo trình (GT-09: 49.223 trang / ~16 giờ trên 4 GPU)


def page_layer(page: dict) -> str | None:
    """Lớp chữ của một trang checkpoint như extract_pdf thấy khi dò chữ hỏng; None cho trang scan / trắng / trang không còn lớp chữ."""
    if page.get("method") in LAYER_METHODS:
        return page.get("text") or ""
    if page.get("reason") in LAYER_REASONS and page.get("garbled_text") is not None:
        return page["garbled_text"]
    return None


def old_reason(page: dict) -> str | None:
    """Lý do lỗi lớp chữ đang ghi trong checkpoint (REASON_PAGE / REASON_DOC), None nếu không có."""
    r = page.get("reason")
    return r if r in (REASON_PAGE, REASON_DOC) else None


def plan_checkpoint(ck: dict, vocab: frozenset[str] | None, unaccented: frozenset[str] | None,
                    th_old: Thresholds = GIAO_TRINH_THRESHOLDS_G3, th_new: Thresholds = GIAO_TRINH_THRESHOLDS) -> dict:
    """
    So quyết định OCR của ngưỡng cũ và mới cho một checkpoint PDF.

    Returns:
        {"pages": số trang, "layer_pages": số trang có lớp chữ, "mismatch": số trang mà ngưỡng cũ cho lý do khác checkpoint,
         "extra": [{"page", "reason", "signals", "oov", "oddchar"}] trang `text` / `tcvn3` nay phải OCR}.
    """
    pages = ck.get("pages") or []
    layer = [page_layer(p) for p in pages]
    old = plan_garbled(layer, th_old, vocab=vocab, unaccented=unaccented)
    new = plan_garbled(layer, th_new, vocab=vocab, unaccented=unaccented)
    mismatch = sum(1 for p, r in zip(pages, old) if p.get("reason") != REASON_FORCED and old_reason(p) != r)
    extra = []
    for i, (p, r) in enumerate(zip(pages, new)):
        if r and p.get("method") in LAYER_METHODS:
            m = page_measures(layer[i], vocab, unaccented)
            extra.append({"page": i, "reason": r, "signals": signals_from_measures(m, th_new),
                          "oov": round(m["oov"][0], 4) if m["oov"] else None, "oddchar": m["oddchar"][0]})
    return {"pages": len(pages), "layer_pages": sum(t is not None for t in layer), "mismatch": mismatch, "extra": extra}


def _one(path: Path, vocab: frozenset[str] | None, unaccented: frozenset[str] | None) -> dict | None:
    """Đọc một checkpoint và lập kế hoạch (None với file không phải PDF / lỗi / bỏ qua)."""
    ck = json.loads(path.read_text(encoding="utf-8"))
    if ck.get("format") != "pdf" or ck.get("error") or ck.get("skipped"):
        return None
    out = plan_checkpoint(ck, vocab, unaccented)
    out.update(sha256=ck["sha256"], path=(ck.get("paths") or [""])[0], nganh=ck.get("nganh", ""),
               methods=Counter(p.get("method") for p in ck.get("pages") or []))
    return out


def summarize(docs: list[dict]) -> dict:
    """Tóm tắt: số trang / tài liệu OCR thêm theo lý do, tín hiệu, ngành; giờ GPU ước tính; số trang ngưỡng cũ không dựng lại đúng."""
    extra = [(d, e) for d in docs for e in d["extra"]]
    by_signal = Counter(s for _, e in extra for s in e["signals"])
    n = len(extra)
    return {
        "pdf_checkpoints": len(docs), "layer_pages": sum(d["layer_pages"] for d in docs),
        "text_pages": sum(d["methods"].get(m, 0) for d in docs for m in LAYER_METHODS),
        "already_ocr_pages": sum(d["methods"].get("ocr_vlm", 0) for d in docs),
        "mismatch_pages": sum(d["mismatch"] for d in docs),
        "extra_pages": n, "extra_docs": sum(1 for d in docs if d["extra"]),
        "extra_by_reason": dict(Counter(e["reason"] for _, e in extra)),
        "extra_by_signal": dict(by_signal.most_common()),
        "extra_only_new_signals": sum(1 for _, e in extra if e["signals"] and set(e["signals"]) <= {"oov", "oddchar"}),
        "extra_by_nganh": dict(Counter(d["nganh"] for d, _ in extra).most_common()),
        "gpu_hours_4gpu": round(n / PAGES_PER_SEC_4GPU / 3600, 2),
        "top_docs": [{"path": d["path"], "extra": len(d["extra"]), "pages": d["pages"]}
                     for d in sorted(docs, key=lambda d: -len(d["extra"]))[:25] if d["extra"]],
    }


def run(data_root: Path, jobs: int = 16, limit: int | None = None) -> dict:
    """Lập kế hoạch cho mọi checkpoint giáo trình, ghi summary.json + pages.csv vào OUT_DIR; trả về bản tóm tắt."""
    vocab = load_vocab(data_root / SYLLABLES_REL)
    if vocab is None:
        raise FileNotFoundError(f"thiếu {data_root / SYLLABLES_REL}: tín hiệu unknown / oov cần tập âm tiết")
    unaccented = load_unaccented(data_root / UNACCENTED_REL)
    files = sorted((data_root / TEXT_DIR).glob("*.json"))[:limit]
    with Pool(jobs) as pool:
        docs = [d for d in pool.imap_unordered(partial(_one, vocab=vocab, unaccented=unaccented), files, chunksize=8) if d]
    summary = summarize(docs)
    out = data_root / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    with (out / "pages.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sha256", "path", "nganh", "page", "reason", "signals", "oov", "oddchar"])
        for d in sorted(docs, key=lambda d: d["path"]):
            for e in d["extra"]:
                w.writerow([d["sha256"], d["path"], d["nganh"], e["page"], e["reason"], "+".join(e["signals"]), e["oov"], e["oddchar"]])
    return summary
