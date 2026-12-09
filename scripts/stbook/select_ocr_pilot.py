"""
Chọn bộ trang mẫu stbook để thử mô hình OCR khi có GPU (SB-09, quy trình ở docs/sources/STBOOK_OCR.md). Chỉ chạy CPU.

Mỗi tầng là một kiểu trang khó đã thấy khi soát dữ liệu, lấy ngẫu nhiên theo seed; tầng "random" là trang bất kỳ để ước lượng tỷ lệ lỗi
trên cả kho. Mỗi sách góp tối đa MAX_PER_BOOK trang một tầng. Ảnh là ảnh gốc nhúng trong PDF (không nén lại). Đầu ra đúng định dạng của
đợt so sánh engine OCR (pages.jsonl + pages/), nên chạy thẳng được bằng scripts/ocr_bakeoff/run_engine.py --bakeoff-dir <out>.

Cách chạy:
    uv run --no-sync python scripts/stbook/select_ocr_pilot.py --data-root data [--seed 42] [--overwrite]
"""

import argparse
import json
import os
import random
import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

sys.path[0] = str(Path(__file__).resolve().parents[2])

import pymupdf  # noqa: E402

from vi_corpus.ocr_bakeoff.pages import page_image_bytes  # noqa: E402
from vi_corpus.stbook import clean  # noqa: E402

# Tầng hiếm đứng trước: một trang chỉ thuộc một tầng, tầng đứng trước được chọn trước. Giá trị = số trang lấy.
QUOTAS = {"facsimile": 30, "logo_over_text": 20, "flagged": 20, "foreign_script": 30, "ocr_baseline": 30, "ocr_retry": 40,
          "footnote_continued": 30, "table": 80, "footnote": 80, "random": 150}
MAX_PER_BOOK = 4
_LOGO_IN_TEXT = re.compile(r"(?<=[a-zà-ỹ,] )ST(?= [a-zà-ỹ])")
_FOREIGN = re.compile(r"[฀-໿ក-៿Ѐ-ӿ一-鿿]")  # Thái, Lào, Khmer, Kirin, Hán


def page_strata(text: str, info: dict, previous: str) -> list[str]:
    """Các tầng mà một trang thuộc về, xét trên chữ OCR hiện có (`previous` = chữ trang liền trước)."""
    out = ["random"]
    tier = info.get("tier", "")
    if info.get("status") == "flagged":
        out.append("flagged")
    if tier == "baseline":
        out.append("ocr_baseline")
    if tier.endswith("rp110"):
        out.append("ocr_retry")
    if clean._FACSIMILE.search(text):
        out.append("facsimile")
    if _LOGO_IN_TEXT.search(text):
        out.append("logo_over_text")
    if len(_FOREIGN.findall(text)) >= 50:
        out.append("foreign_script")
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if len(lines) >= 20 and sum(len(ln) < 25 for ln in lines) >= 0.6 * len(lines):
        out.append("table")
    blocks = clean._blocks(text)
    if blocks and clean.split_footnotes(blocks)[1]:
        out.append("footnote")
    # Chú thích trang trước bị cắt giữa câu: trang này có thể mở phần chú thích bằng đoạn nối không có số.
    before = clean._blocks(previous)
    if before and blocks:
        notes = clean.split_footnotes(before)[1]
        if notes and not clean.ends_sentence(" ".join(notes[-1])) and clean._starts_lower(blocks[-1][0]):
            out.append("footnote_continued")
    return out


def scan_book(path: str) -> tuple[str, dict, dict[str, list[int]]]:
    """Một file OCR -> (đường dẫn, thông tin sách, {tầng: chỉ số trang})."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    pages, infos = data["pages"], data.get("page_info") or [{}] * len(data["pages"])
    found: dict[str, list[int]] = defaultdict(list)
    for i, (text, info) in enumerate(zip(pages, infos)):
        text = text or info.get("rejected_text", "")
        for stratum in page_strata(text, info, pages[i - 1] if i else ""):
            found[stratum].append(i)
    meta = {"slug": data.get("category_slug"), "pdf_path": data["pdf_path"], "title": (data.get("book") or {}).get("title")}
    return path, meta, dict(found)


def choose(books: list[tuple[str, dict, dict]], seed: int) -> list[tuple[str, dict, int, str]]:
    """Chọn trang theo QUOTAS -> [(file OCR, thông tin sách, chỉ số trang, tầng)]; không trang nào lặp lại."""
    rng = random.Random(seed)
    taken: set[tuple[str, int]] = set()
    out = []
    for stratum, quota in QUOTAS.items():
        pool = [(path, meta, i) for path, meta, found in books for i in found.get(stratum, [])]
        rng.shuffle(pool)
        per_book: Counter = Counter()
        count = 0
        for path, meta, i in pool:
            if count >= quota:
                break
            if (path, i) in taken or (stratum != "random" and per_book[path] >= MAX_PER_BOOK):
                continue
            taken.add((path, i))
            per_book[path] += 1
            out.append((path, meta, i, stratum))
            count += 1
    return out


def main() -> int:
    """Quét kho OCR, chọn trang, ghi ảnh + pages.jsonl + chữ OCR hiện tại. Trả về 1 nếu bộ trang đã tồn tại."""
    p = argparse.ArgumentParser(description="Chọn bộ trang mẫu stbook để thử mô hình OCR (SB-09).")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--out", type=Path, default=None, help="Mặc định <data-root>/processed/ocr_stbook_pilot.")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=32)
    p.add_argument("--overwrite", action="store_true", help="Ghi đè bộ trang đã có (kết quả engine cũ trong runs/ sẽ lệch trang).")
    args = p.parse_args()
    out = args.out or args.data_root / "processed/ocr_stbook_pilot"
    if (out / "pages.jsonl").exists() and not args.overwrite:
        print(f"Đã có {out}/pages.jsonl; thêm --overwrite nếu muốn chọn lại.")
        return 1
    files = sorted(str(f) for f in (args.data_root / "interim/stbook_ocr").glob("*/*.json"))
    with Pool(args.workers) as pool:
        books = pool.map(scan_book, files, chunksize=1)
    chosen = choose(books, args.seed)
    (out / "pages").mkdir(parents=True, exist_ok=True)
    (out / "current_text").mkdir(exist_ok=True)
    records = []
    for n, (path, meta, i, stratum) in enumerate(chosen, 1):
        page_id = f"S{n:03d}"
        with pymupdf.open(args.data_root / meta["pdf_path"]) as doc:
            image, ext = page_image_bytes(doc[i])
        (out / "pages" / f"{page_id}.{ext}").write_bytes(image)
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        info = (data.get("page_info") or [{}] * len(data["pages"]))[i]
        (out / "current_text" / f"{page_id}.txt").write_text(data["pages"][i] or info.get("rejected_text", ""), encoding="utf-8")
        records.append({"page_id": page_id, "set": "B", "image": f"pages/{page_id}.{ext}", "gt": None, "flags": {stratum: True},
                        "source": {"kind": "stbook", "slug": meta["slug"], "product_id": Path(path).stem, "title": meta["title"],
                                   "page": i + 1}})
    with open(out / "pages.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    counts = Counter(c[3] for c in chosen)
    available = {s: sum(len(found.get(s, [])) for _, _, found in books) for s in QUOTAS}
    summary = {"seed": args.seed, "pages": len(records), "books": len({c[0] for c in chosen}),
               "chosen": {s: counts[s] for s in QUOTAS}, "available_in_corpus": available}
    (out / "selection.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
