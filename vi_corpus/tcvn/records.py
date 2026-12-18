"""
Adapter ingest của `tcvn_qcvn` (TV-02): tiêu chuẩn / quy chuẩn kỹ thuật, phần `section == "TCVN"` của HF `tmquan/thuvienphapluat-vn-vbpl` (scripts/tcvn/download.py ghi
raw/tcvn_qcvn/tcvn-00000-of-00001.parquet, 18.944 dòng).

Mỗi dòng một bản ghi (`doc_id = tcvn_qcvn:<id>:0`, `id` là mã văn bản trên thuvienphapluat.vn). Chữ: cột `vn_text` qua `vi_corpus.tcvn.clean`. Chia phần theo LÔ `BATCH_ROWS` dòng
(lô thứ k thuộc phần k % N). `meta.lineage_url` = `url` của trang nguồn. Văn bản rỗng sau làm sạch bị bỏ (đếm vào log).
"""

import json
import re
import logging
import random
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq

from vi_corpus.common.garbled import load_vocab
from vi_corpus.common.registry import SourceSpec
from vi_corpus.common.schema import make_doc_id, text_sha256
from vi_corpus.sea.reader import source_files
from vi_corpus.tcvn.clean import CLEAN_VERSION, clean_tcvn
from vi_corpus.vjol.extract import SYLLABLES_REL

logger = logging.getLogger("vi_corpus")

REVISION = "705ade585384108ded5fc30f40a06fe110bdff22"  # revision HF đã tải (scripts/tcvn/download.py)
BATCH_ROWS = 200
COLUMNS = ["id", "doc_type", "doc_number", "year", "issuer", "legal_area", "title", "url", "pdf_url", "has_pdf", "vn_chars", "vn_text"]


_IDENT = re.compile(r"\b([A-Za-z0-9]*[A-Za-z]{2,}[A-Za-z0-9]*)\s+((?:[A-Za-z]?\d+[A-Za-z]?\s+)*?)((?:19|20)\d\d)\b")


def tcvn_ident(title: str | None) -> str:
    """
    Định danh dedup mờ của tiêu chuẩn, dạng "số~phần|năm|" (cùng khuôn `dedup.doc_ident`), lấy từ `title` ("TCVN 14160 2 2024 Giong cay..." -> "14160~14160 2|2024|").

    Lấy dải số / mã phần đứng giữa ký hiệu (TCVN, QCVN...) và năm đầu tiên; phần khác nhau (14160-1 cam, 14160-2 bưởi, 7835 X01 / X02) cho định danh khác nhau,
    nên chỉ gộp mờ khi gần y hệt. Không tách được thì trả "" (chưa rõ: cũng chỉ gộp ở ngưỡng cao nhất). A1 của soát lại.
    """
    m = _IDENT.search(title or "")
    if not m or not m.group(2).split():
        return ""
    parts = m.group(2).split()
    number = re.sub(r"\D", "", parts[0]).lstrip("0") or parts[0]
    return f"{number}~{' '.join(parts)}|{m.group(3)}|"


def _record(spec: SourceSpec, rel: str, row: dict, vocab: frozenset[str] | None, with_meta: bool, stats: dict) -> dict | None:
    """Bản ghi của một dòng parquet, hoặc None (đếm lý do vào stats) khi không còn chữ."""
    raw = row.get("vn_text") or ""
    text, clean_stats = clean_tcvn(raw, vocab)
    if not text.strip():
        stats["no_text"] = stats.get("no_text", 0) + 1
        return None
    rec = {"doc_id": make_doc_id(spec.key, str(row["id"]), 0), "source_key": spec.key, "source_path": rel,
           "source_sha256": text_sha256(raw), "text": text, "language": None, "domain": spec.domain, "license": spec.license,
           "owner": spec.owner, "rights_status": spec.rights_status, "quality_band": None, "reason_codes": [], "token_count": None,
           "dedup_family_id": None}
    if with_meta:
        rec["meta"] = json.dumps({
            "id": str(row["id"]), "title": row.get("title"), "doc_type": row.get("doc_type"), "year": row.get("year"), "issuer": row.get("issuer"),
            "legal_area": row.get("legal_area"), "url": row.get("url"), "lineage_url": row.get("url"), "hf_revision": REVISION,
            "clean_version": CLEAN_VERSION, "clean": clean_stats, "ident_override": tcvn_ident(row.get("title")),
        }, ensure_ascii=False)
    return rec


def _batches(spec: SourceSpec, data_root: Path) -> Iterator[tuple[int, str, list[dict]]]:
    """Duyệt mọi lô `BATCH_ROWS` dòng theo thứ tự file rồi dòng: sinh (số thứ tự lô k, đường dẫn file, các dòng)."""
    k = 0
    for path in source_files(spec, data_root):
        rel = str(path.relative_to(data_root)) if path.is_relative_to(data_root) else str(path)
        for batch in pq.ParquetFile(path).iter_batches(batch_size=BATCH_ROWS, columns=COLUMNS):
            yield k, rel, batch.to_pylist()
            k += 1


def iter_records(spec: SourceSpec, data_root: Path, with_meta: bool = False, shard: tuple[int, int] | None = None,
                 ids: set[str] | None = None, **_) -> Iterator[dict]:
    """Sinh bản ghi của phần `shard` (hoặc cả nguồn); `ids` (tập mã trần của `read_ids_file`, phần sau dấu ":") chỉ giữ các văn bản có mã trong tập."""
    i_shard, n_shard = shard or (0, 1)
    vocab = load_vocab(data_root / SYLLABLES_REL)
    if vocab is None:
        logger.warning("tcvn_qcvn: không thấy %s, bỏ bước ghép chữ tách", SYLLABLES_REL)
    stats: dict = {}
    for k, rel, rows in _batches(spec, data_root):
        if k % n_shard != i_shard:
            continue
        for row in rows:
            if ids is not None and str(row["id"]) not in ids:
                continue
            rec = _record(spec, rel, row, vocab, with_meta, stats)
            if rec is not None:
                yield rec
    if stats:
        logger.info("tcvn_qcvn: dòng không thành bản ghi: %s", stats)


def sample_records(spec: SourceSpec, data_root: Path, n: int, seed: int | str, shard: tuple[int, int] | None = None,
                   ids: set[str] | None = None) -> list[dict]:
    """Lấy `n` bản ghi theo seed (xáo mọi dòng), hoặc hết khi `n` lớn (`--take-all`)."""
    if n >= 10**12:
        return list(iter_records(spec, data_root, with_meta=True, shard=shard, ids=ids))
    rng = random.Random(f"{seed}:{spec.key}")
    vocab = load_vocab(data_root / SYLLABLES_REL)
    rows = [(rel, r) for _, rel, batch in _batches(spec, data_root) for r in batch if ids is None or str(r["id"]) in ids]
    rng.shuffle(rows)
    out, stats = [], {}
    for rel, row in rows:
        if len(out) >= n:
            break
        rec = _record(spec, rel, row, vocab, True, stats)
        if rec is not None:
            out.append(rec)
    return sorted(out, key=lambda r: r["doc_id"])
