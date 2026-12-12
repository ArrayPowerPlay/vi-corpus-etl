"""
Adapter ingest của FinePDFs (F1): bản ghi theo schema chung từ parquet của HF, mỗi văn bản một bản ghi.

- `finepdfs_edu_vi`: phát tất cả văn bản; nối nhãn chủ đề (`topic`) từ topics.parquet nếu F2 đã chạy (NS-27, không loại file nào).
- `finepdfs_vi`: chỉ phát văn bản có id trong selected_ids.parquet (F2) và KHÔNG có trong Edu (id đã chuẩn hoá, `layout.normalize_id`).
  Thiếu selected_ids.parquet thì báo lỗi thay vì lặng lẽ nạp 1,23 triệu văn bản lạc đề (NS-20).
- Chia phần `shard=(I, N)`: đơn vị là row group (`layout.shard_units`), đọc từng row group, không nạp cả file 4,4 GB vào RAM.
- Lấy mẫu (`token_budget`): chạy thử 10.000 đoạn không cần đọc cả kho; xem `iter_records`.
Làm sạch theo trang: `vi_corpus.finepdfs.pages.clean_doc`. Dedup, ngôn ngữ, chất lượng do pipeline chung làm.
"""

import json
import logging
import random
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq

from vi_corpus.common.registry import SourceSpec
from vi_corpus.common.schema import text_sha256
from vi_corpus.finepdfs.layout import (FULL_KEY, READ_COLUMNS, edu_ids, host_of, normalize_id, parquet_files, read_selected, read_topics,
                                       row_group_units, shard_units)
from vi_corpus.finepdfs.pages import clean_doc

logger = logging.getLogger("vi_corpus")

# Phiên bản code của adapter, nằm trong vân tay stage ingest khi nguồn có trong --mix (đổi chẻ trang / meta thì ingest chạy lại, không đụng nguồn khác).
RECORDS_VERSION = "5"  # 5 = bỏ dòng chỉ chứa chỗ giữ ảnh `![..](image)`; 4 = bỏ trang VNI-Windows, đổi / bỏ trang TCVN3; 3 = tách chữ dính của docling (fix_fused); 2 = FP-A: bỏ trang font VNI, sửa ñ -> đ
ROWS_PER_UNIT_SAMPLE = 50  # chế độ lấy mẫu: mỗi row group chỉ lấy ngần này văn bản ngẫu nhiên để mẫu trải đều trên nhiều row group
SAMPLE_OVERSHOOT = 3  # chế độ lấy mẫu: đọc đủ ngần này lần số token cần (stage chunk lấy mẫu xuống số đoạn yêu cầu)


def _mean(xs: list[float] | None) -> float | None:
    """Trung bình của danh sách số (None nếu rỗng)."""
    return round(sum(xs) / len(xs), 4) if xs else None


def row_to_record(spec: SourceSpec, rel_path: str, row: dict, topics: dict, with_meta: bool = True) -> dict | None:
    """
    Một dòng parquet thành bản ghi schema chung; None nếu sau làm sạch không còn chữ.

    `source_sha256` là sha256 của `text` GỐC (lineage không phụ thuộc cách làm sạch). `meta` ghi số đếm từng bước làm sạch trang.
    """
    raw_text = row.get("text") or ""
    hf_id = normalize_id(row.get("id"))
    text, st = clean_doc(raw_text, row.get("page_ends"), row.get("per_page_languages"))
    if not text:
        return None
    sha = text_sha256(raw_text)
    rec = {
        # `id` của HF KHÔNG duy nhất (14 id lặp ở Edu, 313 ở bộ đầy đủ: cùng một PDF / WARC offset tách thành nhiều phần văn bản khác nhau), nên thêm 8 ký tự đầu sha256 văn bản gốc
        "doc_id": f"{spec.key}:{hf_id}:{sha[:8]}",
        "source_key": spec.key,
        "source_path": rel_path,
        "source_sha256": sha,
        "text": text,
        "language": None,
        "domain": spec.domain,
        "license": spec.license,
        "owner": spec.owner,
        "rights_status": spec.rights_status,
        "quality_band": None,
        "reason_codes": [],
        "token_count": None,
        "dedup_family_id": None,
    }
    if with_meta:
        topic, prob, tier = topics.get(hf_id, (None, None, None))
        fw = row.get("fw_edu_scores") or []
        rec["meta"] = json.dumps({
            "hf_id": hf_id, "url": row.get("url"), "host": host_of(row.get("url")), "dump": row.get("dump"), "date": row.get("date"),
            "extractor": row.get("extractor"), "is_truncated": row.get("is_truncated"), "token_count_hf": row.get("token_count"),
            "n_pages": st.pages, "fw_edu_max": max(fw) if fw else None, "fw_edu_mean": _mean(fw), "duplicate_count": row.get("duplicate_count"),
            "topic": topic, "topic_prob": prob, "topic_tier": tier,
            "page_lines_removed": st.lines_removed, "pages_dropped_lang": st.dropped_lang, "pages_dropped_empty": st.dropped_empty, "pages_dropped_vni": st.dropped_vni, "pages_enye_fixed": st.enye_fixed, "words_fused_fixed": st.fused_fixed, "pages_tcvn3_fixed": st.tcvn3_fixed,
        }, ensure_ascii=False)
    return rec


def iter_records(spec: SourceSpec, data_root: Path, with_meta: bool = True,
                 shard: tuple[int, int] | None = None, token_budget: int | None = None, seed: int = 42) -> Iterator[dict]:
    """
    Sinh bản ghi của một nguồn FinePDFs.

    Args:
        spec:         Nguồn (`finepdfs_edu_vi` hoặc `finepdfs_vi`).
        data_root:    Thư mục gốc dữ liệu.
        with_meta:    Thêm khoá "meta".
        shard:        (I, N): chỉ đọc các row group thuộc phần I trong N phần.
        token_budget: Chế độ lấy mẫu (chạy thử, thay `--take-all`): đọc các row group theo thứ tự ngẫu nhiên (theo seed), mỗi row group lấy
                      ROWS_PER_UNIT_SAMPLE văn bản ngẫu nhiên, dừng khi tổng token HF đủ ngân sách. None = lấy hết.
        seed:         Hạt giống của chế độ lấy mẫu.

    Raises:
        FileNotFoundError: `finepdfs_vi` mà chưa có selected_ids.parquet (chưa chạy F2).
    """
    files = parquet_files(spec, data_root)
    if not files:
        logger.warning("Nguồn %s: không thấy file parquet ở %s", spec.key, spec.path)
        return
    selected: set[str] | None = None
    excluded: frozenset[str] = frozenset()
    if spec.key == FULL_KEY:
        selected = read_selected(data_root)
        if selected is None:
            raise FileNotFoundError("finepdfs_vi cần processed/finepdfs_filter/selected_ids.parquet (bộ lọc chủ đề F2): "
                                    "chạy `scripts/finepdfs/filter.py --step select` trước (docs/design/FinePDFs.md mục 5)")
        excluded = edu_ids(data_root)
    topics = read_topics(data_root)
    units = shard_units(row_group_units(files), shard)
    rng = random.Random(f"{seed}:{spec.key}")
    if token_budget is not None:
        rng.shuffle(units)
    cols = [c for c in READ_COLUMNS if c in pq.ParquetFile(files[0]).schema_arrow.names]
    skipped: Counter = Counter()
    budget = token_budget
    handles: dict[int, pq.ParquetFile] = {}
    for fi, rg in units:
        if budget is not None and budget <= 0:
            break
        path = files[fi]
        rel = str(path.relative_to(data_root)) if path.is_relative_to(data_root) else str(path)
        pf = handles.setdefault(fi, pq.ParquetFile(path))
        rows = pf.read_row_group(rg, columns=cols).to_pylist()
        if token_budget is not None:
            rows = rng.sample(rows, min(ROWS_PER_UNIT_SAMPLE, len(rows)))
        for row in rows:
            hf_id = normalize_id(row.get("id"))
            if selected is not None and hf_id not in selected:
                skipped["not_selected"] += 1
                continue
            if hf_id in excluded:
                skipped["in_edu"] += 1
                continue
            rec = row_to_record(spec, rel, row, topics, with_meta)
            if rec is None:
                skipped["empty_after_clean"] += 1
                continue
            if budget is not None:
                budget -= row.get("token_count") or 0
            yield rec
        del rows
    if skipped:
        logger.info("%s: bỏ %s", spec.key, ", ".join(f"{k}={v}" for k, v in sorted(skipped.items())))

