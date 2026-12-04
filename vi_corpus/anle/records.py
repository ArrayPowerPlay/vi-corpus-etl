"""
Adapter ingest của `anle` (AL-06): nối chữ đã làm sạch từ PDF với nhãn của bản ViLA (HF `tmquan/anle-toaan-gov-vn`, revision d612492).

Mỗi PDF duy nhất (một sha256) một bản ghi; có 44 nhóm PDF trùng byte (90 file), mã của mọi file nằm trong `meta.doc_names`, nhãn lấy từ file có mã nhỏ nhất.
Chữ: checkpoint `interim/anle_text/` (vi_corpus.anle.extract không cần, dùng chung bộ trích VJOL) -> làm sạch (vi_corpus.anle.clean) -> che PII (vi_corpus.anle.pii).
Văn bản có trang `needs_ocr` (lớp chữ rơi chữ, chờ OCR GPU) bị loại khỏi kho cho tới khi OCR xong (meta không có, chỉ ghi log và đếm) vì nửa văn bản thủng giữa còn tệ hơn không có.

`meta` dùng cùng khoá với phap_luat (`so_hieu`, `ngay_ban_hanh` dd/mm/yyyy) để `dedup.doc_ident` dùng được (dedup_ident), cộng nhãn của ViLA (loại vụ việc, cấp xét xử, toà, án lệ...).
Quyền (rights_status) lấy từ registry (K-41: open). K-38: nhãn chỉ nằm trong meta, không chèn vào chữ huấn luyện; tiền tố do `scripts/cpt_pack.py --use-metadata-prefix` thêm.
"""

import hashlib
import json
import logging
import random
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq

from vi_corpus.anle.clean import clean_anle_pages
from vi_corpus.anle.layout import METADATA_REL, TEXT_DIR
from vi_corpus.anle.pii import mask_pii
from vi_corpus.common.garbled import load_vocab
from vi_corpus.common.registry import SourceSpec
from vi_corpus.common.schema import make_doc_id, text_sha256
from vi_corpus.common.state import read_json
from vi_corpus.vjol.extract import SYLLABLES_REL
from vi_corpus.vjol.reocr import page_defects, page_flags

logger = logging.getLogger("vi_corpus")

VILA_REVISION = "d612492"  # revision của HF tmquan/anle-toaan-gov-vn đã tải (NS-03)
LABEL_COLS = ["doc_name", "official_document_id", "issued_date", "category", "instance_level", "court", "court_level", "is_precedent",
              "precedent_number", "confidence", "flags", "year", "web_url", "pdf_url", "num_pages"]
CLEAN_VERSION = "8"  # 7 = vòng 7 rà soát: quốc hiệu chỉ khớp chữ hoa (không xoá "nước Cộng hòa xã hội chủ nghĩa Việt Nam" trong thân văn bản), cắt khối chữ ký chữ hoa khi không có "Nơi nhận", "Điều N" không tách đoạn giữa câu, PII: số tiền không bị che thành số tài khoản, biển số "24B1 - 738.55"; 6 = tín hiệu quốc hiệu hỏng; 3 = vòng 1 đọc tay: bỏ trang lệch dấu / rơi chữ lẻ; 2 = "Nơi nhận" dạng "* Nơi nhận:" và dính chữ ký, quốc hiệu dính dòng; 1 = AL-04..06 bản đầu; đổi khi sửa clean.py / pii.py để ai cần biết chữ nào do bản làm sạch nào


def load_labels(data_root: Path) -> dict[str, dict]:
    """Nhãn ViLA theo `doc_name` (chỉ các cột nhẹ, không đọc `markdown` và các cột trích dẫn)."""
    table = pq.read_table(data_root / "raw" / "anle" / METADATA_REL, columns=LABEL_COLS)
    return {r["doc_name"]: r for r in table.to_pylist()}


def _ddmmyyyy(iso: str | None) -> str | None:
    """Ngày ISO "2021-03-11" sang "11/03/2021" (dạng `doc_ident` đọc); giá trị lạ giữ nguyên, thiếu thì None."""
    if not iso:
        return None
    parts = str(iso)[:10].split("-")
    return f"{parts[2]}/{parts[1]}/{parts[0]}" if len(parts) == 3 else str(iso)


def _ident_scope(label: dict) -> str | None:
    """Phạm vi của số hiệu cho `doc_ident`: băm ngắn của (toà, đuôi chữ của số hiệu như "DS-GĐT"); cùng số + ngày nhưng khác toà hoặc khác loại thì không phải cùng một văn bản."""
    if not label:
        return None
    suffix = (label.get("official_document_id") or "").split("/")[-1].upper()
    key = f"{(label.get('court') or '').strip().lower()}|{suffix}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:6]


def _checkpoints(data_root: Path, limit: int | None = None) -> Iterator[dict]:
    """Checkpoint trích chữ đọc được, theo thứ tự sha256; bỏ file lỗi / bị skip."""
    for path in sorted((data_root / TEXT_DIR).glob("*.json"))[:limit]:
        done = read_json(path)
        if done and not done.get("error") and not done.get("skipped"):
            yield done


DEFECT_SIGNALS = ("dropped_letters", "tone_shift")  # trang có lớp chữ rơi chữ / lệch dấu lẻ (không đủ để OCR cả bài) bị bỏ, không để chữ sai vào kho


def _pages_text(done: dict, vocab: frozenset[str] | None) -> tuple[list[str], int]:
    """Chữ từng trang; trang lớp chữ lỗi lẻ (DEFECT_SIGNALS) thành "" và được đếm. Trả (danh sách chữ, số trang bị bỏ)."""
    out, dropped = [], 0
    for p in done["pages"]:
        if p["method"] == "text" and any(f in DEFECT_SIGNALS for f in page_flags(page_defects(p["text"], vocab))):
            out.append("")
            dropped += 1
        else:
            out.append(p["text"])
    return out, dropped


def _record(spec: SourceSpec, done: dict, labels: dict[str, dict], with_meta: bool, stats: dict, vocab: frozenset[str] | None = None) -> dict | None:
    """Bản ghi của một checkpoint, hoặc None (đếm lý do vào stats) nếu còn trang chờ OCR hoặc không có chữ."""
    if any(p["method"] == "needs_ocr" for p in done["pages"]):
        stats["pending_ocr"] = stats.get("pending_ocr", 0) + 1
        return None
    pages, dropped = _pages_text(done, vocab)
    stats["defect_pages_dropped"] = stats.get("defect_pages_dropped", 0) + dropped
    text, clean_stats = clean_anle_pages(pages)
    text, pii = mask_pii(text)
    if not text.strip():
        stats["no_text"] = stats.get("no_text", 0) + 1
        return None
    names = sorted({Path(p).stem for p in done["paths"]})
    label = next((labels[n] for n in names if n in labels), None) or {}
    rec = {"doc_id": make_doc_id(spec.key, done["sha256"], 0), "source_key": spec.key, "source_path": done["paths"][0],
           "source_sha256": text_sha256(text), "text": text, "language": None, "domain": spec.domain, "license": spec.license,
           "owner": spec.owner, "rights_status": spec.rights_status, "quality_band": None, "reason_codes": [], "token_count": None,
           "dedup_family_id": None}
    if with_meta:
        rec["meta"] = json.dumps({
            "doc_name": names[0], "doc_names": names, "pdf_sha256": done["sha256"], "pages": len(done["pages"]),
            "so_hieu": label.get("official_document_id"), "ngay_ban_hanh": _ddmmyyyy(label.get("issued_date")),
            "category": label.get("category"), "instance_level": label.get("instance_level"), "court": label.get("court"),
            "court_level": label.get("court_level"), "is_precedent": label.get("is_precedent"), "precedent_number": label.get("precedent_number"),
            "year": int(label["year"]) if label.get("year") else None, "label_confidence": label.get("confidence"), "label_flags": label.get("flags") or [],
            "ident_scope": _ident_scope(label), "web_url": label.get("web_url"), "pdf_url": label.get("pdf_url"), "labels_found": bool(label),
            "lineage_url": label.get("web_url"), "vila_revision": VILA_REVISION, "clean_version": CLEAN_VERSION,
            "clean": clean_stats, "pii_masked": pii, "defect_pages_dropped": dropped,
        }, ensure_ascii=False)
    return rec


def iter_records(spec: SourceSpec, data_root: Path, limit_files: int | None = None, with_meta: bool = False, **_) -> Iterator[dict]:
    """Sinh bản ghi `anle` từ checkpoint (mỗi PDF duy nhất một bản ghi); cuối lượt ghi log số văn bản bị bỏ (chờ OCR, không có chữ)."""
    labels = load_labels(data_root) if with_meta else {}
    stats: dict = {}
    vocab = load_vocab(data_root / SYLLABLES_REL)
    for done in _checkpoints(data_root, limit_files):
        rec = _record(spec, done, labels, with_meta, stats, vocab)
        if rec is not None:
            yield rec
    if stats:
        logger.info("anle: văn bản không thành bản ghi: %s", stats)


def sample_records(spec: SourceSpec, data_root: Path, n: int, seed: int | str, ids: set[str] | None = None) -> list[dict]:
    """
    Lấy `n` bản ghi ngẫu nhiên (theo seed) của `anle`, hoặc hết nếu n lớn hơn số bản ghi (`--take-all`). `ids` (`--ids-file`, dòng `anle:<doc_name>`)
    chỉ giữ văn bản có doc_name trong tập.
    """
    rows = [r for r in iter_records(spec, data_root, with_meta=True)
            if ids is None or ids & set(json.loads(r["meta"])["doc_names"])]
    return sorted(random.Random(f"{seed}:{spec.key}").sample(rows, n), key=lambda r: r["doc_id"]) if n < len(rows) else rows
