"""
Công cụ soát tay kết quả pipeline stbook (vòng lặp ở docs/project/TASKS.md mục M). Chỉ đọc, chạy CPU, chạy từ gốc repo.

    uv run --no-sync python scripts/stbook/review_run.py stats <run>               # kept / rejected, mã lý do, ngôn ngữ, token
    uv run --no-sync python scripts/stbook/review_run.py suspects <run> [--n 3]    # đếm dấu hiệu bẩn trong đoạn được giữ, kèm ví dụ
    uv run --no-sync python scripts/stbook/review_run.py show <run> [--status kept | --reason <mã>] [--n 12] [--seed 1] [--width 600]
    uv run --no-sync python scripts/stbook/review_run.py page <product_id> "chuỗi"  # tìm trang OCR gốc chứa chuỗi, in kèm trang trước
    uv run --no-sync python scripts/stbook/review_run.py render <product_id> 156 157 --out trang.png   # ảnh trang (từ 0) để so bằng mắt

Dấu hiệu bẩn chỉ bắt lỗi ĐÃ BIẾT; lỗi mới chỉ thấy khi đọc tay (`show`) và so với ảnh (`render`).
"""

import argparse
import json
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path[0] = str(Path(__file__).resolve().parents[2])

import pyarrow.parquet as pq  # noqa: E402

SUSPECTS = {
    "vlm_meta": r"(?i)there is no text|no text (on|in) the|the image (is|provided|shows)|transcri(be|ption) is|as requested",
    "html_md": r"</?(table|tr|td|br|sup|sub)\b|!\[|```|\*\*[^*\n]{2,}\*\*",
    "imprint": r"Chịu trách nhiệm (xuất bản|nội dung)|Chế bản vi tính|Đọc sách mẫu|nộp lưu chiểu|CXBIPH",
    "toc_leader": r"(\.\s?){10,}|…{4,}",
    "page_hdr_inline": r"(?<=[a-zà-ỹ,] )\d{1,4} [A-ZÀ-Ỹ]{3,}( [A-ZÀ-Ỹ.]{2,}){2,}",
    "st_logo": r"(?m)(^| )ST( |$)",
    "dash_pagerefs": r"[–—-] \d{1,3}(, \d{1,4}){5,}",
    "footnote_cite": r"(?m)^\W{0,4}\d{1,2}[.)]? .{0,200}(Sđd|Tlđd|Ibid)",
    "note_mark": r"[^\W\d_](?<!m)[¹²³⁴⁵⁶⁷⁸⁹⁰]|[”\"’][¹²³⁴⁵⁶⁷⁸⁹⁰]|[^\W\d_]\d\*",
    "url_mail": r"https?://|www\.|@\w+\.",
    "repeat_word": r"\b(\w+)( \1){4,}\b",
    "cjk": r"[一-鿿]{20,}",
    "cyr": r"[а-яА-Я]{4,}( [а-яА-Я]+){10,}",
}


def load_run(data_root: Path, run: str) -> list[dict]:
    """Các đoạn của một lần chạy, sau tầng dedup."""
    return pq.read_table(data_root / "processed/pipeline_runs" / run / "05_dedup.parquet").to_pylist()


def load_ocr(data_root: Path, product_id: str) -> dict:
    """File OCR của một cuốn theo product_id."""
    return json.loads(next((data_root / "interim/stbook_ocr").glob(f"*/{product_id}.json")).read_text(encoding="utf-8"))


def stats(rows: list[dict]) -> None:
    """In số đoạn theo trạng thái, mã lý do, ngôn ngữ và token giữ lại."""
    print(len(rows), dict(Counter(r["status"] for r in rows)))
    print("mã lý do của đoạn bị loại", Counter(c for r in rows for c in r["reason_codes"] if r["status"] != "kept").most_common())
    print("ngôn ngữ", Counter(r["language"] for r in rows).most_common(10))
    print("token giữ lại", sum(r["token_count"] for r in rows if r["status"] == "kept"))


def suspects(rows: list[dict], n: int) -> None:
    """Đếm đoạn được giữ có dấu hiệu bẩn đã biết, in n ví dụ mỗi loại, và số đoạn văn mở đầu bằng chữ thường."""
    kept = [r for r in rows if r["status"] == "kept"]
    rng = random.Random(0)
    print("đoạn được giữ", len(kept))
    for name, pattern in SUSPECTS.items():
        hits = []
        for r in kept:
            m = re.search(pattern, r["text"])
            if m:
                hits.append((r["doc_id"], r["text"][max(0, m.start() - 100):m.end() + 100].replace("\n", " ⏎ ")))
        print(f"== {name}: {len(hits)}")
        for doc_id, snippet in rng.sample(hits, min(n, len(hits))):
            print("    ", doc_id, "|", snippet[:260])
    broken = sum(1 for r in kept for p in r["text"].split("\n\n")[1:] if p[:1].islower() and not re.match(r"[a-zđ]\)", p))
    print("đoạn văn mở đầu bằng chữ thường (câu có thể bị đứt)", broken)


def show(rows: list[dict], status: str, reason: str | None, n: int, seed: int, width: int) -> None:
    """In ngẫu nhiên n đoạn (theo trạng thái hoặc mã lý do bị loại) để đọc tay."""
    pool = [r for r in rows if (reason in r["reason_codes"] and r["status"] != "kept" if reason else r["status"] == status)]
    print("tổng", len(pool))
    for r in random.Random(seed).sample(pool, min(n, len(pool))):
        text = r["text"]
        print(f"\n######## {r['doc_id']} {r['source_path'].split('stbook/')[-1]} codes={r['reason_codes']} status={r['status']}")
        print(text if not width or len(text) <= 2 * width else text[:width] + "\n   [...]\n" + text[-width:])


def find_page(data_root: Path, product_id: str, needle: str) -> None:
    """In trang OCR gốc đầu tiên chứa chuỗi (chỉ số từ 0), kèm trang trước."""
    pages = load_ocr(data_root, product_id)["pages"]
    for i, page in enumerate(pages):
        if needle in " ".join(page.split()):
            for j in range(max(0, i - 1), i + 1):
                print(f"----- trang {j}\n{pages[j]}")
            return
    print("không thấy")


def render(data_root: Path, product_id: str, indexes: list[int], out: Path) -> None:
    """Ghép ảnh các trang (chỉ số từ 0) thành một file PNG."""
    from PIL import Image

    from vi_corpus.stbook.layout import render_page

    pdf = data_root / load_ocr(data_root, product_id)["pdf_path"]
    tiles = [render_page(str(pdf), i, dpi=80).convert("RGB") for i in indexes]
    sheet = Image.new("RGB", (sum(t.width + 20 for t in tiles), max(t.height for t in tiles)), "black")
    x = 0
    for tile in tiles:
        sheet.paste(tile, (x, 0))
        x += tile.width + 20
    sheet.save(out)
    print(out)


def main() -> int:
    """Đọc tham số và gọi lệnh con."""
    p = argparse.ArgumentParser(description="Soát tay kết quả pipeline stbook.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("stats", "suspects", "show"):
        s = sub.add_parser(name)
        s.add_argument("run")
        if name != "stats":
            s.add_argument("--n", type=int, default=3 if name == "suspects" else 12)
        if name == "show":
            s.add_argument("--status", default="kept")
            s.add_argument("--reason")
            s.add_argument("--seed", type=int, default=1)
            s.add_argument("--width", type=int, default=600)
    s = sub.add_parser("page")
    s.add_argument("product_id")
    s.add_argument("needle")
    s = sub.add_parser("render")
    s.add_argument("product_id")
    s.add_argument("pages", type=int, nargs="+")
    s.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.cmd == "page":
        find_page(args.data_root, args.product_id, args.needle)
    elif args.cmd == "render":
        render(args.data_root, args.product_id, args.pages, args.out)
    else:
        rows = load_run(args.data_root, args.run)
        if args.cmd == "stats":
            stats(rows)
        elif args.cmd == "suspects":
            suspects(rows, args.n)
        else:
            show(rows, args.status, args.reason, args.n, args.seed, args.width)
    return 0


if __name__ == "__main__":
    sys.exit(main())
