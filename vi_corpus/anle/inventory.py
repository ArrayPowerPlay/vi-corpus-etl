"""
Kiểm kê PDF `anle` (AL-02): số file đủ / cắt cụt, số trang so với ViLA, lớp chữ, trang cần OCR, chữ lỗi font, PDF trùng, dung lượng,
số ký tự PyMuPDF so với `markdown_chars` của ViLA và lỗi tách dấu (D1) của hai bản chữ.

Đọc raw/anle/pdf, checkpoint interim/anle_text/ (phải trích bằng scripts/anle/extract.py trước) và parquet ViLA. Chỉ đọc, không ghi vào raw / interim.
"""

import json
import re
from collections import Counter
from pathlib import Path
from statistics import median

import pyarrow.parquet as pq

from vi_corpus.anle.layout import METADATA_REL, PDF_REL, TEXT_DIR
from vi_corpus.common.state import read_json

# Chữ cái đơn ASCII đứng riêng rồi tới một từ bắt đầu bằng nguyên âm có dấu: dạng tách dấu của ViLA ("t ỉnh", "x ử", "v ụ").
SPLIT_DIACRITIC = re.compile(r"(?<![\w])[a-zđ] (?=[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ]\w*)")
WORD = re.compile(r"\w+", re.UNICODE)


def split_rate(text: str) -> float:
    """Số chỗ tách dấu (SPLIT_DIACRITIC) trên 1.000 từ của `text`; 0 nếu không có từ nào."""
    words = len(WORD.findall(text))
    return 1000 * len(SPLIT_DIACRITIC.findall(text)) / words if words else 0.0


def is_truncated(path: Path) -> bool:
    """True nếu 1 KiB cuối của PDF không có dấu kết thúc `%%EOF` (file bị cắt khi tải)."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 1024))
        return b"%%EOF" not in f.read()


def _stats(values: list[float]) -> dict:
    """Trung vị, tối đa, tổng của một danh sách số (rỗng thì None)."""
    return {"median": median(values), "max": max(values), "sum": sum(values)} if values else {}


def build_inventory(data_root: Path) -> dict:
    """
    Tính bảng kiểm kê toàn bộ `anle`.

    Returns:
        Dict gồm: số file / dung lượng, file cắt cụt, trùng sha256, lệch số trang, trang theo method / reason, văn bản không có chữ, tỉ lệ ký tự
        PyMuPDF / markdown ViLA, D1 của hai bản chữ, danh sách ngoại lệ (tối đa 15 mỗi loại) để đọc tay.
    """
    raw = data_root / "raw" / "anle"
    vila = {r["doc_name"]: r for r in pq.read_table(raw / METADATA_REL, columns=["doc_name", "num_pages", "markdown_chars", "markdown"]).to_pylist()}
    pdfs = sorted((raw / PDF_REL).glob("*.pdf"))
    truncated = [p.name for p in pdfs if is_truncated(p)]
    ckpts = {}
    for c in (data_root / TEXT_DIR).glob("*.json"):
        d = read_json(c)
        if d:
            ckpts[d["paths"][0] if d.get("paths") else c.stem] = d
    by_sha: dict[str, list[str]] = {}
    for d in ckpts.values():
        by_sha.setdefault(d["sha256"], []).extend(Path(p).name for p in d["paths"])
    dup_groups = [v for v in by_sha.values() if len(v) > 1]
    methods, reasons, signals = Counter(), Counter(), Counter()
    page_mismatch, no_text_docs, errors, ratio, ours_split, vila_split = [], [], [], [], [], []
    ocr_docs = garbled_docs = 0
    for d in ckpts.values():
        name = Path(d["paths"][0]).stem
        if d.get("error") or d.get("skipped"):
            errors.append({"doc": name, "error": d.get("error") or d.get("skipped")})
            continue
        pages = d["pages"]
        methods.update(p["method"] for p in pages)
        reasons.update(p["reason"] for p in pages if p.get("reason"))
        signals.update(s for p in pages for s in p.get("signals", []))
        ocr_docs += any(p["method"] == "needs_ocr" for p in pages)
        garbled_docs += any(p.get("garbled_text") is not None for p in pages)
        text = "\n".join(p["text"] for p in pages if p["method"] in ("text", "ocr_vlm"))
        v = vila.get(name)
        if not text.strip():
            no_text_docs.append(name)
        if v:
            if v["num_pages"] != len(pages):
                page_mismatch.append({"doc": name, "pdf": len(pages), "vila": v["num_pages"]})
            if v["markdown_chars"]:
                ratio.append(len(text) / v["markdown_chars"])
            vila_split.append(split_rate(v["markdown"] or ""))
        ours_split.append(split_rate(text))
    missing = sorted(set(vila) - {Path(x).stem for d in ckpts.values() for x in d.get("paths", [])})
    return {
        "pdf_files": len(pdfs), "pdf_bytes": sum(p.stat().st_size for p in pdfs), "vila_docs": len(vila), "checkpoints": len(ckpts),
        "truncated": truncated[:15], "n_truncated": len(truncated), "errors": errors[:15], "n_errors": len(errors),
        "unique_sha256": len(by_sha), "dup_groups": len(dup_groups), "dup_files": sum(len(g) for g in dup_groups), "dup_examples": dup_groups[:5],
        "pages_by_method": dict(methods), "pages_by_reason": dict(reasons), "signals": dict(signals), "docs_with_needs_ocr": ocr_docs, "docs_with_garbled_page": garbled_docs,
        "docs_without_text": len(no_text_docs), "docs_without_text_examples": no_text_docs[:15],
        "page_mismatch": len(page_mismatch), "page_mismatch_examples": page_mismatch[:15], "missing_from_pdf_dir": missing[:15], "n_missing": len(missing),
        "chars_ratio_pymupdf_over_vila": {"median": median(ratio) if ratio else None, "min": min(ratio) if ratio else None, "max": max(ratio) if ratio else None,
                                          "below_0.8": sum(r < 0.8 for r in ratio), "above_1.2": sum(r > 1.2 for r in ratio)},
        "d1_split_per_1000_words": {"pymupdf": _stats(ours_split), "vila": _stats(vila_split),
                                    "pymupdf_over_2": sum(x > 2 for x in ours_split), "vila_over_2": sum(x > 2 for x in vila_split)},
    }


def format_inventory(inv: dict) -> str:
    """Bảng kiểm kê dạng JSON thụt lề (đủ để dán vào docs/sources/ANLE.md)."""
    return json.dumps(inv, ensure_ascii=False, indent=1)
