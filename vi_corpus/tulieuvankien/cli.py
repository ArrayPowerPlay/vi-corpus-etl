"""
Dòng lệnh của `scripts/tulieuvankien/crawl.py` (TL-02): tải `tulieuvankien.dangcongsan.vn` về `<data-root>/raw/tulieuvankien/`.

Các bước (`--mode`):
    list    danh mục: 4 chuyên mục văn bản + 7 chuyên mục sách + widget hỗn hợp (HTML redraw nguyên byte) rồi dựng `index.jsonl`
    docs    như `list` nhưng chỉ 4 chuyên mục văn bản
    books   trang chi tiết mọi cuốn sách (lấy link PDF) rồi dựng lại `index.jsonl`
    pdf     PDF/doc của các nhóm trong `--only` (mặc định mọi nhóm có tệp)
    html    trang chi tiết tin (`news`) và tiểu sử (`bio`)
    all     (mặc định) list -> books -> pdf (dang, cp, cd, books) -> html -> pdf (qppl, cuối cùng vì nhiều nhất)
`--only` chọn nhóm: qppl, dang, cp, cd, books, news, bio. NS-50: bỏ qua `Disallow` PDF/doc của robots.txt, giữ tốc độ dưới ngưỡng.
Mã thoát: 0 xong, 1 còn việc lỗi, 2 trang đổi cấu trúc, 3 WAF chặn 403.
"""

from __future__ import annotations

import argparse
import itertools
import logging
import os
import sys
from collections import Counter
from pathlib import Path

from vi_corpus.common.state import acquire_run_lock, setup_logging

from . import listing as ls
from .client import UA_TLVK, SiteClient, WafBlocked
from .crawler import (ContractError, build_index, crawl_file, crawl_html, crawl_list_page, fetch_module, file_todo,
                      read_index, run_pool)
from .manifest import Manifest, is_pending, load_latest, now_iso
from .storage import TlvkPaths, file_ext, url_key

logger = logging.getLogger("vi_corpus")
MAX_WORKERS = 8
GROUPS = ("qppl", "dang", "cp", "cd", "books", "news", "bio")
OK_STATUS = ("ok", "not_found", "no_pdf")


def build_parser() -> argparse.ArgumentParser:
    """Tạo parser dòng lệnh."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")),
                   help="Thư mục gốc dữ liệu (mặc định: biến SEA_DATA_ROOT hoặc ./data).")
    p.add_argument("--mode", choices=["list", "docs", "books", "pdf", "html", "all"], default="all")
    p.add_argument("--only", default=",".join(GROUPS), help=f"Nhóm cần làm, cách nhau dấu phẩy (mặc định mọi nhóm): {', '.join(GROUPS)}.")
    p.add_argument("--workers", type=int, default=8, help=f"Số luồng (tối đa {MAX_WORKERS}; mặc định 8).")
    p.add_argument("--rps", type=float, default=8.0, help="Số request mỗi giây tối đa cho cả tiến trình (mặc định 8).")
    p.add_argument("--limit-docs", type=int, default=None, help="Chỉ làm N việc đầu của mỗi nhóm/chuyên mục (chạy thử).")
    p.add_argument("--retry-errors", action="store_true", help="Làm lại cả việc lỗi dai dẳng (persistent_error, bad_content, short_page...).")
    p.add_argument("--user-agent", default=UA_TLVK, help="User-Agent tự khai (không giả trình duyệt).")
    p.add_argument("--status", action="store_true", help="Chỉ in tiến độ rồi thoát (đọc đĩa, không cần mạng).")
    return p


def _lim(items: list, n: int | None) -> list:
    """Cắt còn `n` mục đầu (None = giữ nguyên)."""
    return list(itertools.islice(items, n)) if n is not None else items


def run_list(client, paths, manifest, args, cats: dict[str, tuple[str, str]]) -> Counter:
    """Bước list cho các chuyên mục `cats` = {khoá: (đường dẫn, kiểu module)}; ghi dòng `cat` rồi tải các trang chưa xong."""
    counts: Counter = Counter()
    for cat, (path, mtype) in cats.items():
        latest = load_latest(paths.manifest)
        mod = fetch_module(client, paths, cat, path, mtype)
        manifest.append({"kind": "cat", "id": cat, "status": "cat", "total": mod.total, "pages": mod.n_pages,
                         "per_page": mod.per_page, "module_id": mod.id, "at": now_iso()})
        todo = [n for n in range(1, mod.n_pages + 1)
                if is_pending(latest, "list", f"{cat}/{n}", args.retry_errors, paths.list_page(cat, n))]
        logger.info("list %s: %d mục, %d trang, còn %d trang.", cat, mod.total, mod.n_pages, len(todo))
        counts += run_pool(_lim(todo, args.limit_docs), lambda n, c=cat, m=mod: crawl_list_page(client, paths, c, m, n),
                           min(args.workers, MAX_WORKERS), manifest, f"list:{cat}", log_every=200)
    return counts


def selected_cats(groups: set[str], docs_only: bool) -> dict[str, tuple[str, str]]:
    """Chuyên mục cần liệt kê theo `--only` (và chế độ `docs`)."""
    cats = {k: (v, "Article.Document") for k, v in ls.DOC_CATS.items() if k in groups}
    if not docs_only:
        if "books" in groups:
            cats.update({k: (v, "Article.Book") for k, v in ls.BOOK_CATS.items()})
        if groups & {"books", "news", "bio"}:
            cats[ls.MIXED_CAT] = (ls.MIXED_PATH, "*")
    return cats


def run_books(client, paths, manifest, args) -> Counter:
    """Bước books: trang chi tiết của mọi cuốn sách trong index (lấy `file_urls`), rồi dựng lại index."""
    build_index(paths, load_latest(paths.manifest))
    latest = load_latest(paths.manifest)
    todo = [r["url"] for r in read_index(paths) if r["nhom"] == "books"
            and is_pending(latest, "book", url_key(r["url"]), args.retry_errors, paths.html_file(url_key(r["url"])))]
    logger.info("Bước books: %d cuốn cần tải trang chi tiết.", len(todo))
    c = run_pool(_lim(todo, args.limit_docs), lambda p: crawl_html(client, paths, "book", p),
                 min(args.workers, MAX_WORKERS), manifest, "books")
    build_index(paths, load_latest(paths.manifest))
    return c


def run_html(client, paths, manifest, args, groups: set[str]) -> Counter:
    """Bước html: trang chi tiết nhóm `news` / `bio`."""
    latest = load_latest(paths.manifest)
    counts: Counter = Counter()
    for g in ("bio", "news"):
        if g not in groups:
            continue
        todo = [r["url"] for r in read_index(paths) if r["nhom"] == g
                and is_pending(latest, "html", url_key(r["url"]), args.retry_errors, paths.html_file(url_key(r["url"])))]
        logger.info("Bước html %s: %d trang.", g, len(todo))
        counts += run_pool(_lim(todo, args.limit_docs), lambda p: crawl_html(client, paths, "html", p),
                           min(args.workers, MAX_WORKERS), manifest, f"html:{g}", log_every=500)
    return counts


def run_pdf(client, paths, manifest, args, groups: set[str]) -> Counter:
    """Bước pdf: tệp của các nhóm văn bản/sách trong `groups`, mỗi nhóm một lượt theo thứ tự `dang, cp, cd, books, qppl`."""
    counts: Counter = Counter()
    index = read_index(paths)
    for g in ("dang", "cp", "cd", "books", "qppl"):
        if g not in groups:
            continue
        latest = load_latest(paths.manifest)
        todo = [p for p in file_todo(index, {g})
                if is_pending(latest, "file", url_key(p), args.retry_errors, paths.data_file(url_key(p), file_ext(p)))]
        logger.info("Bước pdf %s: %d tệp.", g, len(todo))
        counts += run_pool(_lim(todo, args.limit_docs), lambda p: crawl_file(client, paths, p),
                           min(args.workers, MAX_WORKERS), manifest, f"pdf:{g}", log_every=500)
    return counts


def print_status(paths: TlvkPaths) -> None:
    """In tiến độ: trang list so với tổng, index theo nhóm, tệp đã tải so với cần tải, tin/sách (chỉ đọc đĩa)."""
    latest = load_latest(paths.manifest)
    print(f"[tulieuvankien] raw: {paths.raw} | manifest: {paths.manifest}")
    for (k, i), r in sorted(latest.items()):
        if k == "cat":
            done = sum(1 for (kk, ii), rr in latest.items() if kk == "list" and ii.startswith(i + "/") and rr.get("status") == "ok")
            print(f"  list {i:<7}: {done}/{r.get('pages')} trang ok | tổng {r.get('total')} mục")
    for kind in ("list", "book", "html", "file"):
        c = Counter(r.get("status") for (k, _), r in latest.items() if k == kind)
        if c:
            print(f"  {kind:<5}: {sum(c.values())} dòng | " + ", ".join(f"{s}={n}" for s, n in sorted(c.items())))
    index = read_index(paths)
    if index:
        c = Counter(r["nhom"] for r in index)
        print("  index: " + ", ".join(f"{g}={n}" for g, n in sorted(c.items())))
        for g in ("dang", "cp", "cd", "books", "qppl"):
            fs = file_todo(index, {g})
            ok = sum(1 for p in fs if latest.get(("file", url_key(p)), {}).get("status") == "ok")
            nf = sum(1 for p in fs if latest.get(("file", url_key(p)), {}).get("status") == "not_found")
            size = sum(latest.get(("file", url_key(p)), {}).get("size", 0) for p in fs) / 1e9
            print(f"  tệp {g:<6}: {ok}/{len(fs)} ok, {nf} không còn (404), {size:.2f} GB")


def main(argv: list[str] | None = None) -> int:
    """Chạy bước đã chọn. Trả mã thoát 0 / 1 / 2 / 3 (xem docstring module)."""
    args = build_parser().parse_args(argv)
    paths = TlvkPaths.for_root(args.data_root)
    if args.status:
        print_status(paths)
        return 0
    groups = {g.strip() for g in args.only.split(",") if g.strip()}
    if not groups <= set(GROUPS):
        build_parser().error(f"--only chứa nhóm lạ: {sorted(groups - set(GROUPS))}")
    if args.workers > MAX_WORKERS:
        build_parser().error(f"--workers tối đa {MAX_WORKERS}")
    lock = acquire_run_lock(paths.state)  # noqa: F841 — giữ khoá tới hết lần chạy
    log_file = setup_logging(paths.logs, "tulieuvankien")
    logger.info("=== tulieuvankien | mode=%s | only=%s | rps=%s | log: %s ===", args.mode, sorted(groups), args.rps, log_file)
    client = SiteClient(rps=args.rps, user_agent=args.user_agent, timeout=(10.0, 120.0))
    manifest = Manifest(paths.manifest)
    counts: Counter = Counter()
    try:
        m = args.mode
        if m in ("list", "docs", "all"):
            counts += run_list(client, paths, manifest, args, selected_cats(groups, m == "docs"))
            logger.info("index: %s", dict(build_index(paths, load_latest(paths.manifest))))
        if m in ("books", "all") and "books" in groups:
            counts += run_books(client, paths, manifest, args)
        if m == "pdf":
            counts += run_pdf(client, paths, manifest, args, groups)
        if m == "all":
            counts += run_pdf(client, paths, manifest, args, groups - {"qppl"})
        if m in ("html", "all"):
            counts += run_html(client, paths, manifest, args, groups)
        if m == "all":
            counts += run_pdf(client, paths, manifest, args, groups & {"qppl"})
        bad = {s: n for s, n in counts.items() if s not in OK_STATUS}
        logger.info("Tổng kết: %s | %d request, %d lần 429.", dict(counts), client.n_requests, client.n_429)
        if bad:
            logger.warning("Còn việc lỗi %s: chạy lại để thử lại, hoặc --retry-errors cho lỗi dai dẳng.", bad)
        return 1 if bad else 0
    except ContractError as e:
        logger.error("Trang đổi cấu trúc, dừng: %s", e)
        return 2
    except WafBlocked as e:
        logger.error("%s", e)
        return 3
    except KeyboardInterrupt:
        logger.warning("Đã dừng (Ctrl+C); chạy lại đúng lệnh để tiếp tục.")
        return 130
    finally:
        manifest.close()


if __name__ == "__main__":
    sys.exit(main())
