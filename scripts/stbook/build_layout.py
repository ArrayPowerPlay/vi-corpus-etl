"""
Tính bố cục trang (gạch chú thích, dòng chữ) cho mọi cuốn stbook đã OCR, chạy CPU, song song theo cuốn (ST-02, docs/project/TASKS.md
mục M). Mỗi cuốn ghi một file interim/stbook_layout/<danh-mục>/<product_id>.json (ghi nguyên tử, làm lại khi LAYOUT_VERSION hoặc
kích thước PDF đổi), nên dừng giữa chừng rồi chạy lại chỉ làm phần còn thiếu. Không sửa gì trong interim/stbook_ocr/.

    uv run --no-sync python scripts/stbook/build_layout.py --data-root data [--jobs 48] [--ids 1035,1011] [--limit-books N] [--status]
"""

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path[0] = str(Path(__file__).resolve().parents[2])

from vi_corpus.common.state import read_json, write_json_atomic  # noqa: E402
from vi_corpus.stbook.layout import LAYOUT_VERSION, analyze_pdf, layout_path  # noqa: E402
from vi_corpus.stbook.ocr_books import OCR_DIR  # noqa: E402


def books(data_root: Path) -> list[tuple[str, str, Path]]:
    """(danh mục, product_id, đường dẫn PDF) của mọi cuốn đã có file OCR."""
    out = []
    for path in sorted((data_root / OCR_DIR).glob("*/*.json")):
        done = json.loads(path.read_text(encoding="utf-8"))
        out.append((path.parent.name, path.stem, data_root / done["pdf_path"]))
    return out


def is_done(data_root: Path, slug: str, product_id: str, pdf: Path) -> bool:
    """File bố cục đã có, đúng phiên bản và đúng kích thước PDF."""
    data = read_json(layout_path(data_root, slug, product_id))
    return bool(data) and data.get("version") == LAYOUT_VERSION and data.get("pdf_size") == pdf.stat().st_size


def one_book(data_root: str, slug: str, product_id: str, pdf: str) -> tuple[str, int, int]:
    """Tính và ghi bố cục một cuốn. Trả (product_id, số trang, số trang thấy gạch)."""
    pages = analyze_pdf(Path(pdf))
    write_json_atomic(layout_path(Path(data_root), slug, product_id),
                      {"version": LAYOUT_VERSION, "pdf_size": Path(pdf).stat().st_size, "pages": pages})
    return product_id, len(pages), sum(1 for p in pages if p and p["rule"])


def main() -> int:
    """Đọc tham số, chạy song song các cuốn chưa xong."""
    p = argparse.ArgumentParser(description="Tính bố cục trang stbook (gạch chú thích, dòng chữ).")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--jobs", type=int, default=32)
    p.add_argument("--ids", help="chỉ các product_id này (cách nhau dấu phẩy)")
    p.add_argument("--limit-books", type=int)
    p.add_argument("--status", action="store_true")
    args = p.parse_args()
    todo = books(args.data_root)
    if args.ids:
        wanted = set(args.ids.split(","))
        todo = [b for b in todo if b[1] in wanted]
    todo = todo[:args.limit_books]
    left = [b for b in todo if not is_done(args.data_root, *b)]
    print(f"{len(todo)} cuốn, còn {len(left)} cuốn chưa có bố cục", flush=True)
    if args.status or not left:
        return 0
    start, pages, ruled, failed = time.time(), 0, 0, 0
    with ProcessPoolExecutor(args.jobs) as pool:
        futures = {pool.submit(one_book, str(args.data_root), slug, pid, str(pdf)): pid for slug, pid, pdf in left}
        for k, fut in enumerate(as_completed(futures), 1):
            try:
                _, n, r = fut.result()
                pages, ruled = pages + n, ruled + r
            except Exception as exc:  # noqa: BLE001 - ghi lại rồi làm cuốn khác
                failed += 1
                print(f"lỗi {futures[fut]}: {exc}", flush=True)
            if k % 20 == 0 or k == len(left):
                print(f"{k}/{len(left)} cuốn, {pages} trang, {ruled} trang có gạch, {time.time() - start:.0f}s", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
