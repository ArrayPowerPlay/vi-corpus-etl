"""
Các bước tải của `tulieuvankien` (TL-03, TL-04, TL-05): danh mục (redraw), trang chi tiết sách / tin, PDF.

Mỗi việc ghi file raw nguyên tử rồi mới trả dòng manifest cho `run_pool` (vbpl) ghi, nên `kill -9` chỉ mất việc đang bay.
Danh mục `index.jsonl` luôn dựng lại từ raw `list/` + manifest, không giữ trạng thái riêng.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
from collections import Counter

from vi_corpus.vbpl.crawler import run_pool  # noqa: F401 — xuất lại cho cli

from . import listing as ls
from .client import Resp, SiteClient
from .manifest import now_iso
from .storage import TlvkPaths, absolute, file_ext, url_key, write_bytes_atomic

logger = logging.getLogger("vi_corpus")
MIN_HTML = 1500  # trang chi tiết ngắn hơn số byte này coi là lỗi (trang thật vài chục KB)


class ContractError(RuntimeError):
    """Trang đổi cấu trúc (không tìm thấy module danh sách / không còn bảng): dừng cả lượt (mã thoát 2)."""


def classify(r: Resp) -> str:
    """Trạng thái manifest từ kết quả HTTP: ok / not_found / persistent_error / rate_limited / http_<mã>."""
    if r.status == 200:
        return "ok"
    if r.status == 404:
        return "not_found"
    if r.status == 429:
        return "rate_limited"
    if r.status == 0 or r.status >= 500:
        return "persistent_error"
    return f"http_{r.status}"


def valid_file(ext: str, body: bytes) -> bool:
    """Phần đầu file có khớp đuôi không (chống trang HTML lỗi trả 200): `%PDF`, OLE (doc/xls), `PK` (docx/xlsx), không phải HTML."""
    if not body:
        return False
    head = body[:2048]
    if head.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        return False
    if ext == ".pdf":
        return b"%PDF" in head
    if ext in (".doc", ".xls"):
        return head[:4] == b"\xd0\xcf\x11\xe0" or head[:2] == b"PK"
    if ext in (".docx", ".xlsx"):
        return head[:2] == b"PK"
    return True


def _gz(data: bytes) -> bytes:
    """Nén gzip tất định (mtime 0) để cùng nội dung ra cùng byte."""
    return gzip.compress(data, compresslevel=6, mtime=0)


def read_gz(path) -> bytes:
    """Đọc và giải nén một file `.gz` raw."""
    with gzip.open(path, "rb") as f:
        return f.read()


def fetch_module(client: SiteClient, paths: TlvkPaths, cat: str, page_path: str, mtype: str) -> ls.Module:
    """
    Tải trang chuyên mục (lưu nguyên byte `_category.html.gz`) và trả module kiểu `mtype`.

    Raises:
        ContractError: HTTP khác 200 hoặc không có module kiểu `mtype`.
    """
    r = client.get(absolute(page_path))
    if r.status != 200:
        raise ContractError(f"{cat}: trang chuyên mục HTTP {r.status} {r.error}")
    write_bytes_atomic(paths.list_page(cat, "_category"), _gz(r.body))
    m = ls.pick_module(ls.parse_modules(r.body.decode("utf-8", "replace")), mtype)
    if m is None or m.total <= 0:
        raise ContractError(f"{cat}: không thấy module {mtype} có mục nào (trang đổi cấu trúc?)")
    return m


def crawl_list_page(client: SiteClient, paths: TlvkPaths, cat: str, mod: ls.Module, page_no: int) -> dict:
    """
    Một trang redraw của chuyên mục `cat`: lưu HTML nguyên byte, đếm mục.

    Trạng thái: ok; `short_page` (bảng văn bản ít dòng hơn kỳ vọng); `bad_page` (không có mục nào).
    """
    r = client.post(absolute(ls.redraw_url(mod)), ls.redraw_form(mod, page_no))
    rec = {"kind": "list", "id": f"{cat}/{page_no}", "cat": cat, "page": page_no, "status": classify(r),
           "http": r.status, "attempts": r.attempts, "at": now_iso()}
    if r.error:
        rec["error"] = r.error
    if r.status != 200:
        return rec
    html = r.body.decode("utf-8", "replace")
    if mod.type == "Article.Document":
        n = len(ls.parse_doc_rows(html))
        expect = min(mod.per_page, mod.total - (page_no - 1) * mod.per_page)
        rec["n"], rec["expect"] = n, expect
        if n == 0:
            rec["status"] = "bad_page"
        elif n < expect:
            rec["status"] = "short_page"
    elif mod.type == "Article.Book":
        rec["n"] = len(ls.parse_book_links(html))
        if rec["n"] == 0:
            rec["status"] = "bad_page"
    else:
        rec["n"] = len(ls.parse_mixed_links(html))
        if rec["n"] == 0:
            rec["status"] = "bad_page"
    write_bytes_atomic(paths.list_page(cat, page_no), _gz(r.body))
    return rec


def crawl_html(client: SiteClient, paths: TlvkPaths, kind: str, path: str) -> dict:
    """Trang chi tiết `path` (tin / tiểu sử / sách): lưu HTML nguyên byte; với `kind == "book"` ghi thêm `file_urls`."""
    key = url_key(path)
    r = client.get(absolute(path))
    rec = {"kind": kind, "id": key, "path": path, "status": classify(r), "http": r.status, "attempts": r.attempts,
           "at": now_iso()}
    if r.error:
        rec["error"] = r.error
    if r.status != 200:
        return rec
    if len(r.body) < MIN_HTML:
        rec["status"] = "bad_content"
        return rec
    write_bytes_atomic(paths.html_file(key), _gz(r.body))
    rec["size"] = paths.html_file(key).stat().st_size
    if kind == "book":
        files = ls.parse_book_files(r.body.decode("utf-8", "replace"))
        rec["file_urls"] = files
        if not files:
            rec["status"] = "no_pdf"
    return rec


def crawl_file(client: SiteClient, paths: TlvkPaths, path: str) -> dict:
    """Tải một PDF/doc (`path` = `/upload/...`): kiểm đầu file, ghi nguyên byte, ghi kích thước + sha256."""
    key, ext = url_key(path), file_ext(path)
    r = client.get(absolute(path))
    rec = {"kind": "file", "id": key, "path": path, "ext": ext, "status": classify(r), "http": r.status,
           "attempts": r.attempts, "at": now_iso()}
    if r.error:
        rec["error"] = r.error
    if r.status != 200:
        return rec
    if not valid_file(ext, r.body):
        rec["status"] = "bad_content"
        rec["head"] = r.body[:40].decode("latin-1")
        return rec
    dest = paths.data_file(key, ext)
    write_bytes_atomic(dest, r.body)
    rec["size"] = len(r.body)
    rec["sha256"] = hashlib.sha256(r.body).hexdigest()
    return rec


def build_index(paths: TlvkPaths, latest: dict) -> Counter:
    """
    Dựng lại `index.jsonl` từ `list/` đã tải + dòng `book` trong manifest (TL-03). Bỏ trùng theo URL (gộp hợp các tệp của các dòng trùng).

    Thứ tự ưu tiên: bảng văn bản (có tệp) > sách > bài từ widget hỗn hợp. Trả Counter số bản ghi theo `nhom`.
    """
    recs: dict[str, dict] = {}

    def add(r: dict) -> None:
        """Thêm bản ghi; URL đã có thì gộp `file_urls` (giữ bản có nhiều tệp hơn làm gốc)."""
        k = r["url"] or f"{r['nhom']}:{r.get('so_hieu')}:{r.get('issue_date')}:{r.get('title')}"
        old = recs.get(k)
        if old is None:
            recs[k] = r
            return
        merged = list(dict.fromkeys(old["file_urls"] + r["file_urls"]))  # cùng URL, tệp khác nhau: giữ hợp, không mất tệp
        if len(r["file_urls"]) > len(old["file_urls"]):
            recs[k] = r
        recs[k]["file_urls"] = merged

    def pages(cat: str) -> list[tuple[int, str]]:
        """(số trang, HTML) của các trang `list` đã lưu (đúng trạng thái ok / short_page) của chuyên mục."""
        out = []
        d = paths.list_page(cat, 0).parent
        if not d.is_dir():
            return out
        for f in sorted(d.glob("*.html.gz"), key=lambda p: (len(p.name), p.name)):
            n = f.name.split(".")[0]
            if n.isdigit():
                out.append((int(n), read_gz(f).decode("utf-8", "replace")))
        return out

    for cat in ls.DOC_CATS:
        for pn, html in pages(cat):
            for row in ls.parse_doc_rows(html):
                add({**row, "nhom": cat, "module_id": None, "page_no": pn})
    book_urls: dict[str, str] = {}
    for cat in ls.BOOK_CATS:
        for pn, html in pages(cat):
            for u in ls.parse_book_links(html):
                book_urls.setdefault(u, cat)
    mixed = []
    for pn, html in pages(ls.MIXED_CAT):
        for u, t in ls.parse_mixed_links(html):
            mixed.append((u, t, pn))
            if "/book/" in u:
                book_urls.setdefault(u, "mixed")
    for u, cat in book_urls.items():
        b = latest.get(("book", url_key(u)), {})
        add({"url": u, "nhom": "books", "sach": cat, "so_hieu": "", "title": "", "issue_date": "", "eff_date": "",
             "file_urls": b.get("file_urls", []), "module_id": None, "page_no": None})
    for u, t, pn in mixed:
        g = ls.nhom_of(u)
        if g == "book":
            continue
        add({"url": u, "nhom": "doc_extra" if g == "doc" else g, "so_hieu": "", "title": t, "issue_date": "",
             "eff_date": "", "file_urls": [], "module_id": None, "page_no": pn})
    body = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in recs.values())
    write_bytes_atomic(paths.index, body.encode("utf-8"))
    return Counter(r["nhom"] for r in recs.values())


def read_index(paths: TlvkPaths) -> list[dict]:
    """Đọc `index.jsonl` (rỗng nếu chưa có)."""
    if not paths.index.exists():
        return []
    with open(paths.index, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def file_todo(index: list[dict], groups: set[str]) -> list[str]:
    """Đường dẫn tệp (không trùng, giữ thứ tự) của các bản ghi trong `groups`."""
    seen: dict[str, None] = {}
    for r in index:
        if r["nhom"] in groups:
            for p in r["file_urls"]:
                seen.setdefault(normalize_path_keep(p), None)
    return list(seen)


def normalize_path_keep(p: str) -> str:
    """Đường dẫn tệp giữ nguyên (bỏ host nếu có)."""
    return ls.normalize_path_keep(p)
