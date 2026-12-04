"""
F0: kiểm raw của FinePDFs (docs/design/FinePDFs.md mục 9): kích thước, số dòng, schema, cột điểm rỗng, độ lệch `page_ends`, độ thẳng hàng của
các mảng theo trang, Edu ⊂ bộ đầy đủ?, id trùng. Chỉ đọc cột cần thiết (cột `id` toàn bộ, các cột nhẹ của một số row group rải đều).
"""

import json
import logging
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

from vi_corpus.common.registry import SOURCES
from vi_corpus.finepdfs.layout import EDU_KEY, FULL_KEY, SOURCE_KEYS, normalize_id, parquet_files, row_group_units
from vi_corpus.finepdfs.pages import page_bounds

logger = logging.getLogger("vi_corpus")

SCORE_COLUMNS = ("fw_edu_scores", "fw_edu_v2_scores", "dclm_scores", "ocr_quality_scores")


def check_source(key: str, data_root: Path, sample_units: int = 24) -> dict:
    """
    Số đo của một nguồn.

    Returns:
        dict: files (tên, byte, số dòng, số row group), schema, null_scores (số dòng khác null mỗi cột điểm), pages (độ lệch page_ends,
        độ thẳng hàng mảng theo trang, tỉ lệ extractor / cắt cụt trên mẫu `sample_units` row group rải đều), ids (tổng, trùng sau chuẩn hoá, tập id).
    """
    spec = SOURCES[key]
    files = parquet_files(spec, data_root)
    out: dict = {"key": key, "files": [], "rows": 0}
    ids: list[str] = []
    non_null = Counter()
    for path in files:
        pf = pq.ParquetFile(path)
        out["files"].append({"name": str(path.relative_to(data_root)), "bytes": path.stat().st_size, "rows": pf.metadata.num_rows,
                             "row_groups": pf.metadata.num_row_groups})
        out["rows"] += pf.metadata.num_rows
        names = pf.schema_arrow.names
        score_cols = [c for c in SCORE_COLUMNS if c in names]
        for batch in pf.iter_batches(batch_size=50_000, columns=["id", *score_cols]):
            ids.extend(normalize_id(x) for x in batch.column("id").to_pylist())
            for c in score_cols:
                non_null[c] += batch.num_rows - batch.column(c).null_count
    out["schema"] = [str(f) for f in pq.ParquetFile(files[0]).schema_arrow] if files else []
    out["non_null_scores"] = dict(non_null)
    out["ids"] = {"total": len(ids), "unique": len(set(ids))}
    units = row_group_units(files)
    step = max(1, len(units) // sample_units)
    pages = Counter()
    last_delta: Counter = Counter()
    for fi, rg in units[::step][:sample_units]:
        cols = ["text", "page_ends", "per_page_languages", "fw_edu_scores", "extractor", "is_truncated"]
        for r in pq.ParquetFile(files[fi]).read_row_group(rg, columns=cols).to_pylist():
            n = len(r["page_ends"] or [])
            pages["docs"] += 1
            pages["extractor_" + str(r["extractor"])] += 1
            pages["truncated"] += bool(r["is_truncated"])
            pages["pe_eq_lang"] += n == len(r["per_page_languages"] or [])
            pages["pe_eq_fw_edu"] += n == len(r["fw_edu_scores"] or [])
            if n:
                last_delta[max(-50, min(50, r["page_ends"][-1] - len(r["text"])))] += 1
                b = page_bounds(r["text"], r["page_ends"])
                pages["bounds_cover_text"] += b[0][0] == 0 and b[-1][1] == len(r["text"]) and all(x[1] == y[0] for x, y in zip(b, b[1:]))
    out["pages"] = {"sampled_row_groups": len(units[::step][:sample_units]), **pages,
                    "last_end_minus_len_clamped_to_50": dict(sorted(last_delta.items()))}
    out["_ids"] = ids
    return out


def check_all(data_root: Path, out_path: Path | None = None, sample_units: int = 24) -> dict:
    """Kiểm cả hai bộ và quan hệ giữa chúng; ghi JSON nếu có `out_path`. Trả về kết quả (không kèm danh sách id)."""
    res = {k: check_source(k, data_root, sample_units) for k in SOURCE_KEYS if parquet_files(SOURCES[k], data_root)}
    ids = {k: set(v.pop("_ids")) for k, v in res.items()}
    if EDU_KEY in ids and FULL_KEY in ids:
        inter = len(ids[EDU_KEY] & ids[FULL_KEY])
        res["edu_vs_full"] = {"edu_ids": len(ids[EDU_KEY]), "full_ids": len(ids[FULL_KEY]), "edu_in_full": inter,
                              "edu_only": len(ids[EDU_KEY]) - inter, "full_only": len(ids[FULL_KEY]) - inter}
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res
