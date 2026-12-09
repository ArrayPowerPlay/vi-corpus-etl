"""
Adapter ingest của `finewiki_vi` (WK-02, WK-03, WK-04): bản ghi theo schema chung từ parquet FineWiki (`raw/finewiki_vi/data/viwiki/*.parquet`).

- Một dòng cho mỗi `page_id` (WK-03): FineWiki có 1.713 `page_id` lặp (thừa 3.241 dòng, ~11,7 triệu token, vd "Hà Nội" 3 lần). Trước khi đọc chữ,
  quét hai cột nhỏ `page_id`, `version` của MỌI file (vài giây) rồi giữ dòng có `version` lớn nhất; hoà `version` (cùng bản sửa, 5 trường hợp trên cả bộ)
  thì giữ dòng đứng trước theo (thứ tự file, số thứ tự dòng trong file). Chọn toàn cục nên chia phần hay lấy mẫu đều không sinh trùng `page_id`.
- Chia phần `shard=(I, N)` theo row group (row group thứ k, đếm liên tục qua các file, thuộc phần k % N), như fineweb2_vi / finepdfs_*: mỗi phần chỉ đọc
  row group của mình; dòng thắng của một `page_id` nằm ở đúng một row group nên các phần không giao nhau.
- Lấy mẫu (chạy thử, không `--take-all`): xáo row group theo seed, mỗi row group lấy tối đa `rows_per_group` dòng thắng ngẫu nhiên, tới khi đủ n bài.
  Lấy nhiều bài trong cùng row group (dữ liệu xếp gần theo tên bài) cố ý để mẫu có nhiều bài sơ khai "anh em" cùng khuôn, đúng chỗ cần kiểm dedup mờ (WK-08).
- Đọc từng row group (`read_row_group`), chỉ các cột cần (READ_COLUMNS); cột `wikitext` (cột to nhất) chỉ đọc khi bật dò bài cụt, dùng xong bỏ, không vào bản ghi.
- Làm sạch: vi_corpus.finewiki.clean.clean_text; dò bài cụt trên chữ ĐÃ làm sạch (chú thích `[3]` chen giữa từ làm hỏng mẫu dò): vi_corpus.finewiki.truncation.detect.
  Bài cụt vẫn giữ phần còn lại, chỉ gắn `meta.truncated` (đề xuất WK-Q1).
`doc_id` = `finewiki_vi:<page_id>` (ổn định, không phụ thuộc số phần). `source_sha256` là sha256 của `text` GỐC. `meta` giữ page_id, title, url, date_modified,
version, wikidata_id, has_math, id của FineWiki, cờ bài cụt và số chỗ đã sửa theo từng luật làm sạch.
"""

import hashlib
import json
import logging
import random
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.common.registry import SourceSpec
from vi_corpus.common.schema import text_sha256
from vi_corpus.finewiki.clean import CLEAN_VERSION, clean_text
from vi_corpus.finewiki.truncation import TRUNC_VERSION, detect

logger = logging.getLogger("vi_corpus")

RECORDS_VERSION = "2"  # 2 = thêm meta.stub, meta.body_words, meta.table_ratio (WK-Q2, WK-Q3, NS-80)
STUB_WORDS = 50  # bài sơ khai: thân bài (bỏ dòng tiêu đề "# ...") dưới số từ này (WK-Q3: giữ hết, gắn nhãn để cân ở bước trộn)
META_COLUMNS = ("page_id", "title", "url", "date_modified", "version", "wikidata_id", "has_math", "id")


def adapter_version() -> str:
    """Phiên bản gộp (adapter, luật làm sạch, bộ dò bài cụt) đưa vào vân tay stage ingest: đổi một trong ba thì ingest chạy lại."""
    return f"{RECORDS_VERSION}.{CLEAN_VERSION}.{TRUNC_VERSION}"


def shape_labels(text: str) -> dict:
    """
    Nhãn hình dạng bài để cân ở bước trộn dữ liệu (không dùng để loại, WK-Q2 / WK-Q3, NS-80).

    Returns:
        {"body_words": số từ thân bài (bỏ dòng tiêu đề markdown), "stub": body_words < STUB_WORDS,
         "table_ratio": tỷ lệ dòng bảng markdown ("| ... |") trên số dòng có chữ, làm tròn 3 chữ số}.
    """
    lines = [ln for ln in text.split("\n") if ln.strip()]
    body = [ln for ln in lines if not ln.lstrip().startswith("#")]
    words = sum(len(ln.split()) for ln in body)
    tables = sum(1 for ln in lines if ln.lstrip().startswith("|"))
    return {"body_words": words, "stub": words < STUB_WORDS, "table_ratio": round(tables / len(lines), 3) if lines else 0.0}


def parquet_files(spec: SourceSpec, data_root: Path) -> list[Path]:
    """Các file parquet của nguồn, đã sắp xếp, bỏ thư mục `.cache` của HF."""
    base = Path(spec.path) if Path(spec.path).is_absolute() else data_root / spec.path
    return sorted(p for p in base.rglob("*.parquet") if ".cache" not in p.parts)


def winner_rows(files: list[Path]) -> tuple[list[np.ndarray], dict]:
    """
    Dòng giữ lại của mỗi `page_id` (WK-03, xem docstring module).

    Returns:
        (với mỗi file: mảng bool "dòng này được giữ" theo số thứ tự dòng trong file, thống kê {rows, pages, dup_rows_dropped, version_ties}).
    """
    pids, vers, fidx, ridx = [], [], [], []
    for fi, path in enumerate(files):
        table = pq.read_table(path, columns=["page_id", "version"])
        n = table.num_rows
        pids.append(table.column("page_id").to_numpy(zero_copy_only=False).astype(np.int64))
        vers.append(table.column("version").fill_null(-1).to_numpy(zero_copy_only=False).astype(np.int64))
        fidx.append(np.full(n, fi, dtype=np.int32))
        ridx.append(np.arange(n, dtype=np.int64))
    if not pids:
        return [], {"rows": 0, "pages": 0, "dup_rows_dropped": 0, "version_ties": 0}
    pid, ver, fi_all, ri_all = (np.concatenate(x) for x in (pids, vers, fidx, ridx))
    order = np.lexsort((ri_all, fi_all, -ver, pid))  # theo page_id, rồi version giảm dần, rồi (file, dòng) tăng dần
    first = np.ones(len(order), dtype=bool)
    first[1:] = pid[order][1:] != pid[order][:-1]
    winners = order[first]
    second = np.zeros(len(order), dtype=bool)  # dòng đứng ngay sau dòng thắng, cùng page_id, cùng version: hoà
    second[1:] = ~first[1:] & first[:-1] & (ver[order][1:] == ver[order][:-1])
    keep = [np.zeros(len(r), dtype=bool) for r in ridx]
    for fi in range(len(files)):
        sel = winners[fi_all[winners] == fi]
        keep[fi][ri_all[sel]] = True
    stats = {"rows": int(len(pid)), "pages": int(len(winners)), "dup_rows_dropped": int(len(pid) - len(winners)), "version_ties": int(second.sum())}
    return keep, stats


def plan_units(files: list[Path], keep: list[np.ndarray], shard: tuple[int, int] | None, n: int | None,
               seed: int, rows_per_group: int) -> list[tuple[int, int, list[int]]]:
    """
    Danh sách (file, row group, chỉ số dòng trong row group cần đọc).

    shard: chỉ các row group thuộc phần I trong N (đếm liên tục qua các file). n: None = lấy hết; số = lấy mẫu n bài (xem docstring module).
    """
    i_shard, n_shard = shard or (0, 1)
    units, k = [], 0
    for fi, path in enumerate(files):
        meta = pq.ParquetFile(path).metadata
        offset = 0
        for rg in range(meta.num_row_groups):
            rows = meta.row_group(rg).num_rows
            if k % n_shard == i_shard:
                local = np.flatnonzero(keep[fi][offset:offset + rows]).tolist()
                if local:
                    units.append((fi, rg, local))
            offset += rows
            k += 1
    if n is None:
        return units
    rng = random.Random(f"{seed}:finewiki_vi")
    rng.shuffle(units)
    out, total = [], 0
    for fi, rg, local in units:
        if total >= n:
            break
        take = sorted(rng.sample(local, min(rows_per_group, len(local), n - total)))
        out.append((fi, rg, take))
        total += len(take)
    return sorted(out)


def row_to_record(spec: SourceSpec, rel_path: str, row: dict, stats: Counter) -> dict | None:
    """
    Một dòng FineWiki thành bản ghi schema chung; None nếu sau làm sạch không còn chữ.

    `row["wikitext"]` (nếu có) chỉ dùng để dò bài cụt và khôi phục khối mã vỡ, không vào bản ghi.
    """
    raw = row.get("text") or ""
    text, st = clean_text(raw, row.get("wikitext"))
    if not text:
        stats["empty_after_clean"] += 1
        return None
    stats.update({f"clean_{k}": v for k, v in st.items()})
    trunc = detect(text, row.get("wikitext")) if "wikitext" in row else None
    meta = {c: row.get(c) for c in META_COLUMNS if c != "id"}
    meta["finewiki_id"] = row.get("id")
    if trunc is not None:
        meta.update({"truncated": trunc.truncated, "truncated_sections": trunc.missing_sections, "long_sections": trunc.long_sections,
                     "truncated_chars": trunc.missing_chars})
        stats["has_long_sections"] += trunc.long_sections > 0
        stats["truncated"] += trunc.truncated
        stats["truncated_all"] += trunc.truncated and trunc.missing_sections == trunc.long_sections
    meta["clean"] = dict(st)
    meta.update(shape_labels(text))
    stats["stub"] += meta["stub"]
    return {
        "doc_id": f"{spec.key}:{row.get('page_id')}",
        "source_key": spec.key,
        "source_path": rel_path,
        "source_sha256": text_sha256(raw),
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
        "meta": json.dumps(meta, ensure_ascii=False),
    }


def iter_records(spec: SourceSpec, data_root: Path, shard: tuple[int, int] | None = None, n: int | None = None, seed: int = 42,
                 rows_per_group: int = 250, detect_truncation: bool = True) -> Iterator[dict]:
    """
    Sinh bản ghi của `finewiki_vi` (xem docstring module).

    Args:
        spec:              Nguồn `finewiki_vi`.
        data_root:         Thư mục gốc dữ liệu.
        shard:             (I, N): chỉ đọc row group thuộc phần I trong N phần.
        n:                 None = lấy hết; số = chế độ lấy mẫu n bài.
        seed:              Hạt giống chế độ lấy mẫu.
        rows_per_group:    Chế độ lấy mẫu: số bài tối đa lấy ở mỗi row group.
        detect_truncation: Đọc thêm cột `wikitext` để dò bài cụt (WK-04).
    """
    files = parquet_files(spec, data_root)
    if not files:
        logger.warning("Nguồn %s: không thấy file parquet ở %s", spec.key, spec.path)
        return
    keep, dup_stats = winner_rows(files)
    logger.info("%s: %d dòng, %d page_id; bỏ %d dòng trùng page_id (hoà version: %d)", spec.key, dup_stats["rows"], dup_stats["pages"],
                dup_stats["dup_rows_dropped"], dup_stats["version_ties"])
    units = plan_units(files, keep, shard, n, seed, rows_per_group)
    names = pq.ParquetFile(files[0]).schema_arrow.names
    cols = [c for c in ("text", *META_COLUMNS) if c in names] + (["wikitext"] if detect_truncation and "wikitext" in names else [])
    stats: Counter = Counter()
    handles: dict[int, pq.ParquetFile] = {}
    for fi, rg, local in units:
        path = files[fi]
        rel = str(path.relative_to(data_root)) if path.is_relative_to(data_root) else str(path)
        pf = handles.setdefault(fi, pq.ParquetFile(path))
        rows = pf.read_row_group(rg, columns=cols).take(pa.array(local)).to_pylist()
        for row in rows:
            rec = row_to_record(spec, rel, row, stats)
            if rec is not None:
                stats["records"] += 1
                yield rec
        del rows
    logger.info("%s: %s", spec.key, ", ".join(f"{k}={v}" for k, v in sorted(stats.items())))


def sample_records(spec: SourceSpec, data_root: Path, n: int, cfg) -> list[dict]:
    """Điểm vào từ stage ingest (vi_corpus.pipeline.ingest.sample_text_source): n >= TAKE_ALL thì lấy hết phần `cfg.shard`, không thì lấy mẫu n bài."""
    from vi_corpus.pipeline.config import TAKE_ALL
    return list(iter_records(spec, data_root, shard=cfg.shard, n=None if n >= TAKE_ALL else n, seed=cfg.seed, rows_per_group=cfg.rows_per_file))
