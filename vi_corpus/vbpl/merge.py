"""
Gộp `phap_luat` (dataset HF, nền) với `vbpl` (crawl site, đắp lên) theo ID (V-23, NS-31, mục E0 của TASKS).

Quy tắc cho mỗi ID (`decide`):
    1. Site trả 200 và có chữ thật (>= 200 ký tự sau khi bỏ thẻ) -> `site`.
    2. Site lỗi / đã gỡ / chưa crawl / khung rỗng -> `hf` nếu dataset có chữ thật.
    3. Cả hai không có chữ: site có `hasOriginalPdf` -> `pdf_ocr` (chờ tải PDF + OCR, V-13 / V-17), ngược lại `none`.
    4. (Đề xuất của Claude, ngưỡng chưa được chủ dự án xác nhận, K-31) chữ site ngắn hơn chữ dataset quá `SHORTER_RATIO` (20%)
       -> giữ bản dài hơn (`hf`), cờ `review_shorter_site`. Site dài hơn quá 20% -> vẫn `site`, cờ `site_longer`.
    5. Raw hai nguồn không bị sửa; chỉ ghi bảng gộp.

Bảng đầu ra `processed/phap_luat/phap_luat_merged.parquet`: `id`, `source_used` (site / hf / pdf_ocr / none), `content_html`
(HTML của bản được chọn; rỗng với pdf_ocr / none), `site_status`, `site_sha256` (sha256 của JSON gateway), `hf_sha256`
(sha256 của `content_html` dataset), `site_chars`, `hf_chars`, `flag`. Kèm `merge_report.json` (số theo `source_used` và `flag`).
HTML -> văn bản cho pipeline làm ở bước ingest (V-26, trafilatura); ở đây chỉ đo chữ để quyết định.
"""

from __future__ import annotations

import hashlib
import json
import logging
import multiprocessing as mp
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .manifest import load_latest
from .reader import REAL_TEXT_MIN, html_to_text, read_site_html
from .storage import VbplPaths

logger = logging.getLogger("vi_corpus")
SHORTER_RATIO = 0.20  # K-31: ngưỡng "site ngắn hơn dataset"
BATCH_ROWS = 500

SCHEMA = pa.schema([
    ("id", pa.string()), ("source_used", pa.string()), ("content_html", pa.string()), ("site_status", pa.string()),
    ("site_sha256", pa.string()), ("hf_sha256", pa.string()), ("site_chars", pa.int64()), ("hf_chars", pa.int64()),
    ("flag", pa.string()),
])


def decide(site_status: str, site_html: str | None, site_has_pdf: bool | None, hf_html: str | None,
           shorter_ratio: float = SHORTER_RATIO) -> dict:
    """
    Áp quy tắc gộp cho một ID.

    Args:
        site_status:  `ok` (có JSON / SSR), `gone`, `persistent_error`, `missing` (chưa crawl) hoặc trạng thái lỗi khác.
        site_html:    toàn văn HTML từ site (None nếu không có file).
        site_has_pdf: `hasOriginalPdf` của site (None nếu không biết).
        hf_html:      `content_html` của dataset (None nếu không có dòng).

    Returns:
        dict `source_used`, `content_html`, `site_chars`, `hf_chars`, `flag`.
    """
    site_text = html_to_text(site_html or "") if site_status == "ok" else ""
    hf_text = html_to_text(hf_html or "")
    s_chars, h_chars = len(site_text), len(hf_text)
    s_real, h_real = s_chars >= REAL_TEXT_MIN, h_chars >= REAL_TEXT_MIN
    out = {"site_chars": s_chars, "hf_chars": h_chars}
    if s_real:
        if h_real and s_chars < h_chars * (1 - shorter_ratio):
            return {**out, "source_used": "hf", "content_html": hf_html, "flag": "review_shorter_site"}
        flag = "site_longer" if h_real and s_chars > h_chars * (1 + shorter_ratio) else ""
        return {**out, "source_used": "site", "content_html": site_html, "flag": flag}
    if h_real:
        flag = {"gone": "site_gone", "ok": "site_empty", "missing": "site_not_crawled"}.get(site_status, "site_error")
        return {**out, "source_used": "hf", "content_html": hf_html, "flag": flag}
    if site_status == "ok" and site_has_pdf:
        return {**out, "source_used": "pdf_ocr", "content_html": "", "flag": "needs_pdf_ocr"}
    return {**out, "source_used": "none", "content_html": "",
            "flag": "site_not_crawled" if site_status == "missing" else "no_text"}


def site_info(latest: dict, doc_id: str) -> tuple[str, bool | None, str | None]:
    """(trạng thái site, has_pdf, sha256) của một ID: ưu tiên JSON gateway, rồi SSR dự phòng, rồi `missing`."""
    doc = latest.get(("doc", doc_id))
    if doc and doc.get("status") == "ok":
        return "ok", doc.get("has_pdf"), doc.get("sha256")
    ssr = latest.get(("ssr", doc_id))
    if ssr and ssr.get("status") == "ok":
        return "ok", ssr.get("has_pdf"), ssr.get("sha256")
    return (doc.get("status") if doc else "missing"), (doc or {}).get("has_pdf"), None


def merge_rows(paths: VbplPaths, latest: dict, rows: Iterable[tuple[str, str | None]],
               shorter_ratio: float = SHORTER_RATIO) -> list[dict]:
    """Gộp một lô (id, hf_html): đọc raw site của từng ID rồi `decide`. Trả các dòng của bảng gộp."""
    out = []
    for doc_id, hf_html in rows:
        status, has_pdf, site_sha = site_info(latest, doc_id)
        site_html = read_site_html(paths, doc_id) if status == "ok" else None
        if status == "ok" and site_html is None:  # manifest nói ok mà file mất: coi như chưa crawl
            status = "missing"
        d = decide(status, site_html, has_pdf, hf_html, shorter_ratio)
        out.append({"id": doc_id, "source_used": d["source_used"], "content_html": d["content_html"] or "",
                    "site_status": status, "site_sha256": site_sha if status == "ok" else None,
                    "hf_sha256": hashlib.sha256(hf_html.encode("utf-8")).hexdigest() if hf_html else None,
                    "site_chars": d["site_chars"], "hf_chars": d["hf_chars"], "flag": d["flag"]})
    return out


_CTX: dict = {}


def _worker(rows: list[tuple[str, str | None]]) -> list[dict]:
    """Việc của một tiến trình con (tham số nằm trong `_CTX`, đặt trước khi fork)."""
    return merge_rows(_CTX["paths"], _CTX["latest"], rows, _CTX["ratio"])


def _hf_batches(content_path: Path, seen: set[str]) -> Iterator[list[tuple[str, str | None]]]:
    """Các lô (id, content_html) của dataset, bỏ ID đã gặp; thêm ID vào `seen`."""
    for batch in pq.ParquetFile(content_path).iter_batches(batch_size=BATCH_ROWS, columns=["id", "content_html"]):
        rows = []
        for i, h in zip(batch.column(0).to_pylist(), batch.column(1).to_pylist(), strict=True):
            if i is not None and i not in seen:
                seen.add(i)
                rows.append((i, h))
        if rows:
            yield rows


def run_merge(paths: VbplPaths, sitemap_ids: list[str], metadata_ids: Iterable[str], content_path: Path, out_path: Path,
              jobs: int = 1, shorter_ratio: float = SHORTER_RATIO, limit: int | None = None) -> dict:
    """
    Gộp toàn bộ ID (sitemap ∪ metadata dataset) và ghi `out_path` + `merge_report.json` cạnh nó.

    Args:
        limit: chỉ gộp tối đa N ID đầu mỗi nhóm (chạy thử).
    Returns:
        Báo cáo: tổng, số theo `source_used`, theo `flag`, theo cặp, và tổng ký tự được chọn.
    """
    latest = load_latest(paths.manifest)
    universe = list(dict.fromkeys([*sitemap_ids, *metadata_ids]))
    if limit is not None:
        universe = universe[:limit]
    wanted = set(universe)
    seen: set[str] = set()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".parquet.tmp")
    by_source, by_flag, by_pair = Counter(), Counter(), Counter()
    chars = Counter()

    def hf_filtered() -> Iterator[list[tuple[str, str | None]]]:
        """Lô dataset chỉ giữ ID trong `universe`."""
        for rows in _hf_batches(content_path, set()):
            keep = [(i, h) for i, h in rows if i in wanted and i not in seen]
            seen.update(i for i, _ in keep)
            if keep:
                yield keep

    def rest() -> Iterator[list[tuple[str, str | None]]]:
        """ID thuộc `universe` mà dataset không có dòng content: gộp với hf_html = None."""
        todo = [i for i in universe if i not in seen]
        for k in range(0, len(todo), BATCH_ROWS):
            yield [(i, None) for i in todo[k:k + BATCH_ROWS]]

    _CTX.update(paths=paths, latest=latest, ratio=shorter_ratio)
    with pq.ParquetWriter(tmp, SCHEMA, compression="zstd") as writer:
        def consume(results: Iterable[list[dict]]) -> None:
            """Ghi từng lô kết quả và cộng số liệu."""
            for rows in results:
                writer.write_table(pa.Table.from_pylist(rows, schema=SCHEMA))
                for r in rows:
                    by_source[r["source_used"]] += 1
                    by_flag[r["flag"] or "-"] += 1
                    by_pair[f"{r['source_used']}|{r['flag'] or '-'}"] += 1
                    chars[r["source_used"]] += len(r["content_html"])
                if sum(by_source.values()) % 20000 < BATCH_ROWS:
                    logger.info("Đã gộp %d / %d ID", sum(by_source.values()), len(universe))

        if jobs > 1:
            with mp.get_context("fork").Pool(jobs) as pool:
                consume(pool.imap(_worker, hf_filtered()))
                consume(pool.imap(_worker, rest()))
        else:
            consume(map(_worker, hf_filtered()))
            consume(map(_worker, rest()))
    tmp.replace(out_path)
    report = {"total": len(universe), "by_source_used": dict(by_source), "by_flag": dict(by_flag),
              "by_source_and_flag": dict(sorted(by_pair.items())), "html_chars_by_source": dict(chars),
              "shorter_ratio": shorter_ratio, "real_text_min_chars": REAL_TEXT_MIN}
    (out_path.parent / "merge_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
