"""
Adapter ingest của `cbba_toaan` (CB-02): bản án của congbobanan.toaan.gov.vn, đọc cấu hình `documents` của HF `tmquan/cbba-toaan-gov-vn` (16 file, 1.542.247 dòng).

Mỗi dòng parquet một bản ghi (`doc_id = cbba_toaan:<băm doc_name>:0`, `doc_name` là mã bản án trên cổng). Chữ: cột `markdown` qua `vi_corpus.cbba.clean`
(chia trang, ghép chữ tách, bỏ khuôn bản án, che PII). Không đọc cột trích dẫn (`citations*`) cho nhẹ.

Chia phần: mỗi file chỉ có một row group 100.000 dòng nên chia theo LÔ `BATCH_ROWS` dòng liên tục qua các file (lô thứ k thuộc phần k % N); mọi phần đọc (giải nén) cả file
nhưng chỉ làm sạch lô của mình. `meta` dùng cùng khoá với `anle` / `phap_luat` (`so_hieu`, `ngay_ban_hanh` dd/mm/yyyy, `ident_scope` cùng công thức với anle) để dedup mờ theo định danh
(`SourceProfile.dedup_ident`) gộp được bản án trùng với `anle` và trùng trong chính cbba (cùng số hiệu + toà + ngày).
"""

import json
import logging
import random
import re
from collections.abc import Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.anle.records import _ident_scope as _anle_scope
from vi_corpus.cbba.clean import CLEAN_VERSION, clean_cbba
from vi_corpus.common.garbled import load_vocab
from vi_corpus.common.registry import SourceSpec
from vi_corpus.common.schema import make_doc_id, text_sha256
from vi_corpus.sea.reader import source_files
from vi_corpus.vjol.extract import SYLLABLES_REL

logger = logging.getLogger("vi_corpus")

REVISION = "8ace3afc9c974afd51e12dccbefd4b3ba54ce1ec"  # revision HF đã tải (scripts/cbba/download.py)
BATCH_ROWS = 2000
LABEL_COLS = ["doc_name", "official_document_id", "issued_date", "category", "instance_level", "court", "court_level", "is_precedent",
              "year", "flags", "web_url", "pdf_url", "num_pages", "code"]
COLUMNS = [*LABEL_COLS, "markdown"]


def _ddmmyyyy(iso: str | None) -> str | None:
    """Ngày ISO "2021-03-11" sang "11/03/2021" (dạng `doc_ident` đọc); giá trị lạ giữ nguyên, thiếu thì None."""
    if not iso:
        return None
    parts = str(iso)[:10].split("-")
    return f"{parts[2]}/{parts[1]}/{parts[0]}" if len(parts) == 3 else str(iso)


_LAW_NUMBER = re.compile(r"UBTVQ|/QH\d|NĐ-CP|NQHĐTP|\bNQ-|\bTTLT-|\bTT-(?:BTC|BTP|BCA|BLĐTBXH|BYT|NHNN)|\bCT-TTg(?![A-Za-zĐđ])|\bQĐ-TTg(?![A-Za-zĐđ])", re.IGNORECASE)


def _case_number(value: str | None) -> str | None:
    """Số hiệu bản án; nhãn ViLA đôi khi ghi số của văn bản luật được viện dẫn ("326/2016/UBTVQH14", ~1% dòng) thì bỏ để `doc_ident` không gộp các bản án khác nhau."""
    return None if value and _LAW_NUMBER.search(value) else value


def ident_scope(row: dict) -> str | None:
    """Phạm vi của số hiệu cho `doc_ident`: CÙNG công thức với `anle` (băm của toà + đuôi số hiệu) để bản án trùng giữa hai nguồn có cùng ident và dedup mờ dùng ngưỡng theo định danh."""
    return _anle_scope({"court": row.get("court"), "official_document_id": row.get("official_document_id")})


def _record(spec: SourceSpec, rel: str, row: dict, vocab: frozenset[str] | None, with_meta: bool, stats: dict) -> dict | None:
    """Bản ghi của một dòng parquet, hoặc None (đếm lý do vào stats) khi không còn chữ."""
    raw = row.get("markdown") or ""
    text, clean_stats, pii = clean_cbba(raw, vocab)
    if not text.strip():
        stats["no_text"] = stats.get("no_text", 0) + 1
        return None
    rec = {"doc_id": make_doc_id(spec.key, row["doc_name"], 0), "source_key": spec.key, "source_path": rel,
           "source_sha256": text_sha256(raw), "text": text, "language": None, "domain": spec.domain, "license": spec.license,
           "owner": spec.owner, "rights_status": spec.rights_status, "quality_band": None, "reason_codes": [], "token_count": None,
           "dedup_family_id": None}
    if with_meta:
        rec["meta"] = json.dumps({
            "doc_name": row["doc_name"], "so_hieu": _case_number(row.get("official_document_id")), "so_hieu_raw": row.get("official_document_id"), "ngay_ban_hanh": _ddmmyyyy(row.get("issued_date")),
            "code": row.get("code"), "category": row.get("category"), "instance_level": row.get("instance_level"), "court": row.get("court"),
            "court_level": row.get("court_level"), "is_precedent": row.get("is_precedent"),
            "year": int(row["year"]) if row.get("year") else None, "label_flags": row.get("flags") or [], "pages": row.get("num_pages"),
            "ident_scope": ident_scope(row), "web_url": row.get("web_url"), "pdf_url": row.get("pdf_url"), "lineage_url": row.get("web_url"),
            "hf_revision": REVISION, "clean_version": CLEAN_VERSION, "clean": clean_stats, "pii_masked": pii,
        }, ensure_ascii=False)
    return rec


def _batches(spec: SourceSpec, data_root: Path) -> Iterator[tuple[int, str, pa.RecordBatch]]:
    """Duyệt mọi lô `BATCH_ROWS` dòng theo thứ tự file rồi dòng: sinh (số thứ tự lô k, đường dẫn file, lô Arrow chưa đổi sang dict, để lô của phần khác khỏi tốn công)."""
    k = 0
    for path in source_files(spec, data_root):
        rel = str(path.relative_to(data_root)) if path.is_relative_to(data_root) else str(path)
        for batch in pq.ParquetFile(path).iter_batches(batch_size=BATCH_ROWS, columns=COLUMNS):
            yield k, rel, batch
            k += 1


def iter_records(spec: SourceSpec, data_root: Path, with_meta: bool = False, shard: tuple[int, int] | None = None,
                 ids: set[str] | None = None, **_) -> Iterator[dict]:
    """Sinh bản ghi của phần `shard` (hoặc cả nguồn); `ids` (`--ids-file`, dòng `cbba_toaan:<doc_name>`, ở đây đã bỏ tiền tố nguồn) chỉ giữ các bản án có mã trong tập. Cuối lượt ghi log số dòng bị bỏ."""
    i_shard, n_shard = shard or (0, 1)
    vocab = load_vocab(data_root / SYLLABLES_REL)
    if vocab is None:
        logger.warning("cbba_toaan: không thấy %s, bỏ bước ghép chữ tách", SYLLABLES_REL)
    stats: dict = {}
    for k, rel, batch in _batches(spec, data_root):
        if k % n_shard != i_shard:
            continue
        for row in batch.to_pylist():
            if ids is not None and row["doc_name"] not in ids:
                continue
            rec = _record(spec, rel, row, vocab, with_meta, stats)
            if rec is not None:
                yield rec
    if stats:
        logger.info("cbba_toaan: dòng không thành bản ghi: %s", stats)


def sample_records(spec: SourceSpec, data_root: Path, n: int, seed: int | str, shard: tuple[int, int] | None = None,
                   ids: set[str] | None = None, per_batch: int = 250) -> list[dict]:
    """
    Lấy `n` bản ghi (theo seed), hoặc hết khi `n` lớn (`--take-all`). Chế độ mẫu: xáo thứ tự lô, lấy tối đa `per_batch` dòng ngẫu nhiên mỗi lô cho tới đủ `n`
    (bản án cùng khuôn nằm gần nhau trong file nên lấy theo lô để đo được dedup mờ).
    """
    if n >= 10**12 or ids is not None:  # --take-all hoặc danh sách id tường minh: không lấy mẫu
        return list(iter_records(spec, data_root, with_meta=True, shard=shard, ids=ids))
    rng = random.Random(f"{seed}:{spec.key}")
    vocab = load_vocab(data_root / SYLLABLES_REL)
    files = source_files(spec, data_root)
    plan = [(rel_i, b) for rel_i, p in enumerate(files) for b in range((pq.ParquetFile(p).metadata.num_rows + BATCH_ROWS - 1) // BATCH_ROWS)]
    rng.shuffle(plan)
    out, stats = [], {}
    for file_i, b in plan:
        if len(out) >= n:
            break
        path = files[file_i]
        rel = str(path.relative_to(data_root)) if path.is_relative_to(data_root) else str(path)
        pf = pq.ParquetFile(path)
        rows = None
        for j, batch in enumerate(pf.iter_batches(batch_size=BATCH_ROWS, columns=COLUMNS)):
            if j == b:
                rows = batch.to_pylist()
                break
        if not rows:
            continue
        rng.shuffle(rows)
        for row in rows[:min(per_batch, n - len(out))]:
            rec = _record(spec, rel, row, vocab, True, stats)
            if rec is not None:
                out.append(rec)
    return sorted(out, key=lambda r: r["doc_id"])
