"""
Dòng lệnh của `scripts/vbpl/crawl.py` (V-02): tải `vbpl.vn` về `<data-root>/raw/vbpl/`, có checkpoint, chạy tiếp được.

Các bước (`--mode`):
    docs          (mặc định) JSON gateway cho mọi ID trong sitemap (hoặc `--ids-file`), 6 luồng, 8 req/s
    pdf           PDF gốc của văn bản có `hasOriginalPdf` mà toàn văn rỗng (khung HTML < 120 ký tự); `--with-pdf` chạy sau `docs`
    ssr-fallback  trang SSR cho ID số / UUID lỗi 5xx dai dẳng ở bước `docs`
    ssr-check     đối chiếu 1% văn bản: toàn văn SSR so với gateway (`--ssr-check-pct`)
Mã thoát: 0 xong, 1 còn việc lỗi, 2 hợp đồng gateway sai, 3 WAF chặn 403.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import logging
import os
import sys
import time
from collections import Counter
from pathlib import Path

from vi_corpus.common.state import acquire_run_lock, setup_logging

from . import sitemap as sm
from .client import UA_DEFAULT, GatewayClient, WafBlocked
from .crawler import (CONTRACT_FALLBACK_ID, PDF_HTML_MAX, ContractError, check_ssr, crawl_doc, crawl_pdf, crawl_ssr,
                      is_pending, run_pool, verify_contract)
from .manifest import Manifest, load_latest
from .reader import doc_html, read_doc_data
from .storage import VbplPaths

logger = logging.getLogger("vi_corpus")
MAX_WORKERS = 6
DEFAULT_WORKERS = {"docs": 6, "pdf": 3, "ssr-fallback": 2, "ssr-check": 2}


def build_parser() -> argparse.ArgumentParser:
    """Tạo parser dòng lệnh."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")),
                   help="Thư mục gốc dữ liệu (mặc định: biến SEA_DATA_ROOT hoặc ./data).")
    p.add_argument("--mode", choices=list(DEFAULT_WORKERS), default="docs", help="Bước cần chạy (mặc định docs).")
    p.add_argument("--with-pdf", action="store_true", help="Chạy thêm bước pdf sau bước docs.")
    p.add_argument("--workers", type=int, default=None,
                   help=f"Số luồng (tối đa {MAX_WORKERS}; mặc định theo bước: docs 6, pdf 3, ssr 2).")
    p.add_argument("--rps", type=float, default=8.0, help="Số request mỗi giây tối đa cho cả tiến trình (mặc định 8).")
    p.add_argument("--limit-docs", type=int, default=None, help="Chỉ làm N việc đầu tiên còn lại (để chạy thử).")
    p.add_argument("--ids-file", type=Path, default=None,
                   help="File mỗi dòng một ID (bước docs): thay cho sitemap, giữ nguyên thứ tự (ưu tiên, V-22).")
    p.add_argument("--refresh-sitemap", action="store_true", help="Tải lại sitemap thành bản chụp mới của hôm nay.")
    p.add_argument("--retry-errors", action="store_true",
                   help="Làm lại cả các văn bản đã ghi persistent_error / lỗi khác (mặc định chỉ làm phần chưa có kết quả).")
    p.add_argument("--ssr-check-pct", type=float, default=1.0, help="Tỉ lệ phần trăm văn bản đối chiếu ở bước ssr-check (mặc định 1).")
    p.add_argument("--user-agent", default=UA_DEFAULT, help="User-Agent tự khai (không giả trình duyệt).")
    p.add_argument("--status", action="store_true", help="Chỉ in tiến độ rồi thoát (đọc manifest, không cần mạng).")
    return p


def read_ids_file(path: Path) -> list[str]:
    """Đọc file ID (mỗi dòng một ID, bỏ dòng trống và dòng bắt đầu bằng `#`), giữ thứ tự, bỏ ID trùng / ký tự lạ."""
    seen: set[str] = set()
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and sm.SAFE_ID.match(s) and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def print_status(paths: VbplPaths) -> None:
    """In số văn bản theo trạng thái của từng bước, so với sitemap mới nhất (chỉ đọc đĩa)."""
    snap = sm.latest_snapshot(paths.raw)
    total = len(sm.load_entries(snap)) if snap else 0
    latest = load_latest(paths.manifest)
    print(f"[vbpl] sitemap: {snap.name if snap else 'chưa có'} | {total} ID | manifest: {paths.manifest}")
    for kind in ("doc", "pdf", "ssr", "ssr_check"):
        c = Counter(r.get("status") for (k, _), r in latest.items() if k == kind)
        if c:
            print(f"  {kind:<9}: {sum(c.values())} dòng | " + ", ".join(f"{s}={n}" for s, n in sorted(c.items())))
    docs_done = sum(1 for (k, _), r in latest.items() if k == "doc" and r.get("status") in ("ok", "gone", "empty_data"))
    if total:
        print(f"  còn lại ở bước docs: {max(total - docs_done, 0)} / {total} ({100 * docs_done / total:.1f}% xong)")


def _workers(args: argparse.Namespace, mode: str) -> int:
    """Số luồng cho một bước, kẹp trong [1, 6]."""
    w = args.workers or DEFAULT_WORKERS[mode]
    return max(1, min(MAX_WORKERS, w))


def _limit(items: list, n: int | None) -> list:
    """Cắt danh sách còn `n` mục đầu (None = giữ nguyên)."""
    return list(itertools.islice(items, n)) if n is not None else items


def run_docs(client, paths, manifest, latest, ids, args) -> Counter:
    """Bước docs: JSON gateway cho các ID chưa xong."""
    todo = [i for i in ids if is_pending(latest, paths, "doc", i, args.retry_errors)]
    logger.info("Bước docs: %d ID, còn %d chưa xong%s.", len(ids), len(todo),
                f", làm %d ID đầu" % args.limit_docs if args.limit_docs is not None else "")
    todo = _limit(todo, args.limit_docs)
    return run_pool(todo, lambda i: crawl_doc(client, paths, i), _workers(args, "docs"), manifest, "docs")


def run_pdf(client, paths, manifest, latest, args) -> Counter:
    """Bước pdf: văn bản `ok` có `has_pdf`, khung HTML ngắn, chưa có PDF."""
    todo = [(i, r["pdf_name"]) for (k, i), r in latest.items()
            if k == "doc" and r.get("status") == "ok" and r.get("has_pdf") and r.get("pdf_name")
            and (r.get("html_chars") or 0) < PDF_HTML_MAX and is_pending(latest, paths, "pdf", i, args.retry_errors)]
    todo = _limit(todo, args.limit_docs)
    logger.info("Bước pdf: %d văn bản cần tải PDF.", len(todo))
    return run_pool(todo, lambda t: crawl_pdf(client, paths, t[0], t[1]), _workers(args, "pdf"), manifest, "pdf")


def run_ssr_fallback(client, paths, manifest, latest, slugs, args) -> Counter:
    """Bước ssr-fallback: ID số / UUID đang `persistent_error` ở bước docs."""
    todo = [i for (k, i), r in latest.items()
            if k == "doc" and r.get("status") == "persistent_error" and r.get("id_kind") in ("numeric", "uuid")
            and is_pending(latest, paths, "ssr", i, args.retry_errors)]
    todo = _limit(todo, args.limit_docs)
    logger.info("Bước ssr-fallback: %d văn bản.", len(todo))
    return run_pool(todo, lambda i: crawl_ssr(client, paths, i, slugs.get(i, "")), _workers(args, "ssr-fallback"),
                    manifest, "ssr")


def in_check_sample(doc_id: str, pct: float) -> bool:
    """ID có nằm trong mẫu đối chiếu `pct`% không (chọn xác định theo md5(id), cùng ID luôn cùng kết quả)."""
    return int(hashlib.md5(doc_id.encode("utf-8")).hexdigest(), 16) % 10000 < pct * 100


def run_ssr_check(client, paths, manifest, latest, slugs, args) -> Counter:
    """Bước ssr-check: đối chiếu mẫu `--ssr-check-pct`% văn bản `ok` giữa SSR và gateway."""
    todo = [i for (k, i), r in latest.items()
            if k == "doc" and r.get("status") == "ok" and in_check_sample(i, args.ssr_check_pct)
            and is_pending(latest, paths, "ssr_check", i, args.retry_errors)]
    todo = _limit(todo, args.limit_docs)
    logger.info("Bước ssr-check: %d văn bản.", len(todo))

    def work(doc_id: str) -> dict:
        """Đọc toàn văn gateway đã lưu rồi so với trang SSR."""
        return check_ssr(client, doc_id, slugs.get(doc_id, ""), doc_html(read_doc_data(paths, doc_id)))

    return run_pool(todo, work, _workers(args, "ssr-check"), manifest, "ssr_check")


def main(argv: list[str] | None = None) -> int:
    """Chạy bước đã chọn. Trả mã thoát 0 / 1 / 2 / 3 (xem docstring module)."""
    args = build_parser().parse_args(argv)
    paths = VbplPaths.for_root(args.data_root)
    if args.status:
        print_status(paths)
        return 0
    if args.workers is not None and args.workers > MAX_WORKERS:
        build_parser().error(f"--workers tối đa {MAX_WORKERS}")

    lock = acquire_run_lock(paths.state)  # noqa: F841 — giữ khoá tới hết lần chạy
    log_file = setup_logging(paths.logs, "vbpl")
    logger.info("=== vbpl | mode=%s | rps=%s | log: %s ===", args.mode, args.rps, log_file)
    client = GatewayClient(rps=args.rps, user_agent=args.user_agent)
    manifest = None
    try:
        snap = sm.latest_snapshot(paths.raw)
        if snap is None or args.refresh_sitemap:
            def get(url: str) -> tuple[int, bytes]:
                """Tải một file sitemap qua client (nghỉ 1 giây giữa các file cho lịch sự)."""
                time.sleep(1)
                r = client.get(url)
                return r.status, r.body

            snap = sm.download_snapshot(paths.raw, get)
        entries = sm.load_entries(snap)
        slugs = {e["id"]: e["slug"] for e in entries}
        logger.info("Sitemap %s: %d ID.", snap.name, len(entries))

        probe = next((e["id"] for e in entries if e["id"].isdigit()), CONTRACT_FALLBACK_ID)
        verify_contract(client, probe)
        logger.info("Hợp đồng gateway đạt (văn bản mẫu %s).", probe)

        latest = load_latest(paths.manifest)
        manifest = Manifest(paths.manifest)
        counts: Counter = Counter()
        if args.mode == "docs":
            ids = read_ids_file(args.ids_file) if args.ids_file else [e["id"] for e in entries]
            counts += run_docs(client, paths, manifest, latest, ids, args)
            if args.with_pdf:
                latest = load_latest(paths.manifest)
                counts += run_pdf(client, paths, manifest, latest, args)
        elif args.mode == "pdf":
            counts += run_pdf(client, paths, manifest, latest, args)
        elif args.mode == "ssr-fallback":
            counts += run_ssr_fallback(client, paths, manifest, latest, slugs, args)
        else:
            counts += run_ssr_check(client, paths, manifest, latest, slugs, args)
        bad = {s: n for s, n in counts.items() if s not in ("ok", "gone", "file_missing", "match", "mismatch", "ssr_404")}
        logger.info("Tổng kết: %s | %d request, %d lần 429.", dict(counts), client.n_requests, client.n_429)
        if bad:
            logger.warning("Còn việc lỗi %s: chạy lại để thử lại, hoặc --retry-errors cho persistent_error.", bad)
        return 1 if bad else 0
    except ContractError as e:
        logger.error("Hợp đồng gateway sai, dừng: %s", e)
        return 2
    except WafBlocked as e:
        logger.error("%s", e)
        return 3
    except RuntimeError as e:
        logger.error("Dừng: %s", e)  # vd không tải được sitemap
        return 1
    except KeyboardInterrupt:
        logger.warning("Đã dừng (Ctrl+C); chạy lại đúng lệnh để tiếp tục.")
        return 130
    finally:
        if manifest is not None:
            manifest.close()


if __name__ == "__main__":
    sys.exit(main())
