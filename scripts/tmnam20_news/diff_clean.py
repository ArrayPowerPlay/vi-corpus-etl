"""
TM-04: đo tác dụng của luật làm sạch `clean_tmnam20` trên dữ liệu thật (nhóm (h) của docs/design/QUY_TRINH_XU_LY_NGUON.md: diff trước / sau luật).

Đọc các parquet dưới `<root>/raw/tmnam20_news/<báo>/` (data root thật hoặc data root mẫu của make_sample.py), áp `clean_tmnam20` lên cột `text` rồi in theo báo:
số bài, % bài bị đổi, % ký tự bị bỏ, 12 dòng bị bỏ nhiều nhất (cắt 110 ký tự), số bài bị cắt quá nửa chữ.
Với `--out DIR` ghi thêm: `removed_top_<báo>.txt` (60 dòng bị bỏ nhiều nhất), `diff_examples_<báo>.txt` (ví dụ bị bỏ rải ngẫu nhiên: các dòng bị bỏ kèm dòng liền trước),
`over_cut.txt` (bài bị cắt quá nửa, kèm đầu bài) để đọc tay.

Chạy (CPU, một luồng pyarrow, vài phút cho 30.000 bài):
    uv run --no-sync python scripts/tmnam20_news/diff_clean.py --root <root> [--out <thư mục>] [--max-docs-per-site 3000] [--seed 1]
"""

import argparse
import collections
import glob
import os
import random
import sys
import unicodedata
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from vi_corpus.tmnam20_news.clean import clean_tmnam20  # noqa: E402


def read_docs(root: Path, cap: int, rng: random.Random) -> dict[str, list[str]]:
    """Đọc tối đa `cap` bài mỗi báo (chọn ngẫu nhiên theo row group) từ các parquet mẫu."""
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    by_site: dict[str, list[tuple[str, int]]] = collections.defaultdict(list)
    for f in sorted(glob.glob(str(root / "raw" / "tmnam20_news" / "*" / "*.parquet"))):
        site = Path(f).parent.name
        by_site[site].extend((f, g) for g in range(pq.ParquetFile(f).num_row_groups))
    docs: dict[str, list[str]] = {}
    for site, groups in by_site.items():
        rng.shuffle(groups)
        got: list[str] = []
        for f, g in groups:
            got.extend(x or "" for x in pq.ParquetFile(f).read_row_group(g, columns=["text"], use_threads=False).column("text").to_pylist())
            if len(got) >= cap:
                break
        docs[site] = got[:cap]
    return docs


def removed_lines(before: str, after: str) -> list[tuple[int, str]]:
    """Các dòng của bài gốc (NFC) không còn trong bài sạch, kèm số thứ tự dòng; so theo đa tập (dòng lặp bị bỏ một lần thì chỉ tính một lần)."""
    kept = collections.Counter(x.strip() for x in after.split("\n") if x.strip())
    out = []
    for i, line in enumerate(before.split("\n")):
        s = line.strip()
        if not s:
            continue
        if kept[s] > 0:
            kept[s] -= 1
        else:
            out.append((i, s))
    return out


def main() -> int:
    """Đọc tham số, chạy luật trên mẫu, in bảng theo báo, ghi file mẫu nếu có --out."""
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--max-docs-per-site", type=int, default=3000)
    p.add_argument("--seed", type=int, default=1)
    args = p.parse_args()
    rng = random.Random(args.seed)
    docs = read_docs(args.root, args.max_docs_per_site, rng)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    over_cut = []
    print(f"{'báo':12s} {'bài':>6s} {'đổi %':>7s} {'ký tự bỏ %':>11s} {'cắt >50%':>9s}")
    for site, texts in sorted(docs.items()):
        changed = chars_b = chars_a = cut_half = 0
        top: collections.Counter = collections.Counter()
        examples: list[str] = []
        for t in texts:
            nfc = unicodedata.normalize("NFC", t)
            c = clean_tmnam20(t)
            chars_b += len(nfc)
            chars_a += len(c)
            if c.strip() != nfc.strip():
                changed += 1
                rem = removed_lines(nfc, c)
                for _, s in rem:
                    top[s[:110]] += 1
                if rem and rng.random() < 0.1 and len(examples) < 80:
                    lines = nfc.split("\n")
                    examples.append(f"##### {len(lines)} dòng, bỏ {len(rem)} dòng\n" + "\n".join(f"  [-{i}] " + s[:200] + (f"\n      (dòng liền trước: {lines[i - 1].strip()[:120]})" if i else "") for i, s in rem[:6]) + "\n")
            if nfc.strip() and len(c.strip()) < 0.5 * len(nfc.strip()):
                cut_half += 1
                gone = removed_lines(nfc, c)
                over_cut.append(f"##### {site} | {len(nfc)} -> {len(c)} ký tự | bỏ {len(gone)} dòng\n--- GỐC (đầu):\n{nfc[:400]}\n--- DÒNG BỊ BỎ (tối đa 8, [số dòng] độ dài: đầu dòng):\n"
                                + "\n".join(f"  [{i}] {len(x)}: {x[:110]}" for i, x in gone[:8]) + f"\n--- SẠCH (đầu):\n{c[:250]}\n")
        n = max(1, len(texts))
        print(f"{site:12s} {len(texts):6d} {100 * changed / n:6.1f}% {100 * (chars_b - chars_a) / max(1, chars_b):10.2f}% {cut_half:9d}")
        for line, k in top.most_common(12):
            print(f"      {k:5d}× {line}")
        if args.out:
            (args.out / f"removed_top_{site}.txt").write_text("\n".join(f"{k}\t{line}" for line, k in top.most_common(60)), encoding="utf-8")
            (args.out / f"diff_examples_{site}.txt").write_text("\n".join(examples), encoding="utf-8")
    if args.out:
        (args.out / "over_cut.txt").write_text("\n".join(over_cut[:80]), encoding="utf-8")
        print(f"Đã ghi file mẫu vào {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
