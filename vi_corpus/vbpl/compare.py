"""
So sitemap `vbpl.vn` với dataset HF `phap_luat` (V-20, NS-31): ra các số của bảng E0 trong `docs/project/TASKS.md`.

Đọc `metadata.parquet` (cột `id`) và `content.parquet` (cột `id`, `content_html`) theo lô `iter_batches`, không nạp hết
vào RAM. "Có chữ thật" = ít nhất `REAL_TEXT_MIN` ký tự sau khi bỏ thẻ, `<head>`, `<style>`, `<script>`.

Đầu ra trong `processed/vbpl_compare/`: `summary.json`, `sitemap_only.txt` (ID chỉ có trên site), `hf_only.txt` (ID chỉ có trong
dataset), `hf_thin.txt` (ID trùng nhưng dataset không có chữ thật), `crawl_order.txt` (thứ tự ưu tiên cho V-22: site-only, rồi
hf_thin, rồi phần còn lại).
"""

from __future__ import annotations

import json
import logging
import multiprocessing as mp
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq

from .reader import REAL_TEXT_MIN, html_to_text
from .sitemap import id_kind

logger = logging.getLogger("vi_corpus")
BATCH_ROWS = 1000


def read_id_column(path: Path, column: str = "id") -> Iterator[str]:
    """Đọc lần lượt cột `column` của một file parquet, theo lô."""
    for batch in pq.ParquetFile(path).iter_batches(batch_size=50_000, columns=[column]):
        yield from (v for v in batch.column(0).to_pylist() if v is not None)


def _chars_of_batch(rows: list[tuple[str, str | None]]) -> list[tuple[str, int]]:
    """Số ký tự chữ của từng (id, content_html) trong một lô."""
    return [(i, len(html_to_text(h or ""))) for i, h in rows]


def _content_batches(path: Path) -> Iterator[list[tuple[str, str | None]]]:
    """Các lô (id, content_html) của `content.parquet`."""
    for batch in pq.ParquetFile(path).iter_batches(batch_size=BATCH_ROWS, columns=["id", "content_html"]):
        yield list(zip(batch.column(0).to_pylist(), batch.column(1).to_pylist(), strict=True))


def hf_text_chars(content_path: Path, jobs: int = 1) -> dict[str, int]:
    """
    Số ký tự chữ thật của từng văn bản trong `content.parquet` (`jobs` > 1 thì chia lô cho nhiều tiến trình).

    ID lặp: giữ dòng đầu tiên.
    """
    out: dict[str, int] = {}
    batches = _content_batches(content_path)
    if jobs > 1:
        with mp.get_context("fork").Pool(jobs) as pool:
            results = pool.imap(_chars_of_batch, batches)
            for n, res in enumerate(results, 1):
                for i, c in res:
                    out.setdefault(i, c)
                if n % 20 == 0:
                    logger.info("HF content: %d lô, %d văn bản", n, len(out))
    else:
        for res in map(_chars_of_batch, batches):
            for i, c in res:
                out.setdefault(i, c)
    return out


def compare_sets(sitemap_ids: list[str], meta_ids: set[str], hf_chars: dict[str, int]) -> tuple[dict, dict[str, list[str]]]:
    """
    So tập ID. Trả về (summary, các danh sách ID) với khoá danh sách: sitemap_only, hf_only, hf_thin, crawl_order.

    `hf_thin` = ID có trên cả hai bên mà dataset không có chữ thật (không có dòng content, hoặc dưới `REAL_TEXT_MIN` ký tự).
    """
    site = set(sitemap_ids)
    sitemap_only = [i for i in sitemap_ids if i not in meta_ids]
    hf_only = sorted(meta_ids - site)
    overlap = [i for i in sitemap_ids if i in meta_ids]
    hf_thin = [i for i in overlap if hf_chars.get(i, 0) < REAL_TEXT_MIN]
    summary = {
        "sitemap_total": len(sitemap_ids),
        "sitemap_by_kind": dict(Counter(id_kind(i) for i in sitemap_ids)),
        "hf_metadata_ids": len(meta_ids),
        "hf_content_rows": len(hf_chars),
        "overlap": len(overlap),
        "sitemap_only": len(sitemap_only),
        "sitemap_only_by_kind": dict(Counter(id_kind(i) for i in sitemap_only)),
        "hf_only": len(hf_only),
        "hf_only_by_kind": dict(Counter(id_kind(i) for i in hf_only)),
        "hf_only_with_content_row": sum(1 for i in hf_only if i in hf_chars),
        "hf_only_with_real_text": sum(1 for i in hf_only if hf_chars.get(i, 0) >= REAL_TEXT_MIN),
        "hf_thin": len(hf_thin),
        "hf_thin_without_content_row": sum(1 for i in hf_thin if i not in hf_chars),
        "real_text_min_chars": REAL_TEXT_MIN,
    }
    first = set(sitemap_only)
    second = set(hf_thin)
    order = sitemap_only + [i for i in hf_thin if i not in first]
    order += [i for i in sitemap_ids if i not in first and i not in second]
    return summary, {"sitemap_only": sitemap_only, "hf_only": hf_only, "hf_thin": hf_thin, "crawl_order": order}


def run_compare(sitemap_ids: list[str], metadata_path: Path, content_path: Path, out_dir: Path, jobs: int = 1) -> dict:
    """Đọc dataset, so tập ID với sitemap và ghi 5 file đầu ra vào `out_dir`. Trả về summary."""
    meta_ids = set(read_id_column(metadata_path))
    hf_chars = hf_text_chars(content_path, jobs)
    summary, lists = compare_sets(sitemap_ids, meta_ids, hf_chars)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    for name, ids in lists.items():
        (out_dir / f"{name}.txt").write_text("".join(f"{i}\n" for i in ids), encoding="utf-8")
    return summary
