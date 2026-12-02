"""
Nhật ký `raw/tulieuvankien/manifest.jsonl` (TL-01): dùng lại `Manifest` / `load_latest` của vbpl (append-only, dòng cuối thắng).

`kind`: `cat` (tổng số mục của một chuyên mục lúc crawl), `list` (một trang redraw, id `<chuyên mục>/<pageNo>`), `book`
(trang chi tiết sách + `file_urls`), `html` (trang chi tiết tin/tiểu sử), `file` (PDF/doc, id = `url_key`).
"""

from __future__ import annotations

from pathlib import Path

from vi_corpus.vbpl.manifest import Manifest, load_latest, now_iso  # noqa: F401 — xuất lại

TERMINAL = frozenset({"ok", "not_found", "no_pdf", "cat"})
PERSISTENT = frozenset({"persistent_error", "bad_content", "short_page", "bad_page"})  # chỉ làm lại khi --retry-errors


def is_pending(latest: dict, kind: str, key: str, retry_errors: bool, file: Path | None = None,
               size: int | None = None) -> bool:
    """
    Việc `(kind, key)` còn phải làm không?

    Chưa có dòng, hoặc trạng thái chưa kết thúc (429 / lỗi mạng) → làm. Lỗi dai dẳng → chỉ khi `retry_errors`.
    Trạng thái `ok` mà `file` mất hoặc sai kích thước (so với `size` trong dòng) → làm lại.
    """
    rec = latest.get((kind, key))
    if rec is None:
        return True
    st = rec.get("status")
    if st == "ok":
        if file is None:
            return False
        try:
            return file.stat().st_size != (size if size is not None else rec.get("size", file.stat().st_size))
        except OSError:
            return True
    if st in TERMINAL:
        return False
    if st in PERSISTENT:
        return retry_errors
    return True
