"""
CCN-01: học khuôn đầu / cuối bài theo từng báo của `ccnews_vi` (xem vi_corpus/ccnews/templates.py) và ghi `configs/ccnews/templates.json`.

Đọc cột `plain_text` + `publisher` của mọi file `raw/ccnews_vi/*.parquet` (song song), chỉ giữ 80 từ đầu và 80 từ cuối mỗi bài. Khuôn phải khớp
>= max(--min-count, --min-share x số bài của báo) bài. Cũng ghi bản đọc tay `<out>.review.txt` (khuôn, số bài, báo) để duyệt trước khi dùng.

Chạy (CPU, ~vài phút, RAM ~10 GB):
    uv run --no-sync python scripts/ccnews/learn_templates.py --data-root data [--min-count 100] [--min-share 0.002] [--jobs 48]
"""

import argparse
import collections
import glob
import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.setdefault("OMP_NUM_THREADS", "1")

import pyarrow.parquet as pq  # noqa: E402

from vi_corpus.ccnews.templates import DEFAULT_TEMPLATES, EDGE_WORDS, learn_edge_templates  # noqa: E402


def read_edges(path: str) -> dict[str, list[tuple[tuple, tuple]]]:
    """Một file -> {báo: [(80 từ đầu, 80 từ cuối đảo ngược)]}."""
    t = pq.read_table(path, columns=["plain_text", "publisher"]).to_pydict()
    out: dict[str, list] = collections.defaultdict(list)
    for tx, pub in zip(t["plain_text"], t["publisher"]):
        w = tx.split()
        out[pub or ""].append((tuple(w[:EDGE_WORDS]), tuple(reversed(w[-EDGE_WORDS:]))))
    return out


SHORT_WORDS = 6  # khuôn ngắn hơn ngần này từ phải có >= SHORT_MIN bài (khuôn ngắn dễ là chữ thật)
SHORT_MIN = 300
# Khuôn học được nhưng đọc tay thấy là chữ của bài (câu kết phỏng vấn, đuôi một câu): không bỏ.
DENY = ("PV: Xin cảm ơn ông!", "Liên quan đến vụ", "đồng. Tấm lòng nhân ái")


def keep_template(words: list[str], count: int, tail: bool) -> bool:
    """Giữ khuôn khi đủ dài hoặc đủ nhiều bài, và không nằm trong DENY (`words` của khuôn cuối là thứ tự đảo ngược)."""
    text = " ".join(reversed(words) if tail else words)
    return not any(d in text for d in DENY) and (len(words) >= SHORT_WORDS or count >= SHORT_MIN)


def main() -> int:
    """Đọc tham số, gom đầu / cuối bài theo báo, học khuôn, ghi JSON + bản duyệt tay."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--data-root", type=Path, default=Path("data"))
    ap.add_argument("--min-count", type=int, default=100)
    ap.add_argument("--min-share", type=float, default=0.002)
    ap.add_argument("--jobs", type=int, default=48)
    ap.add_argument("--out", type=Path, default=DEFAULT_TEMPLATES)
    ap.add_argument("--refilter", action="store_true", help="chỉ lọc lại file --out đã có (SHORT / DENY), không đọc raw")
    a = ap.parse_args()
    if a.refilter:
        d = json.loads(a.out.read_text(encoding="utf-8"))
        review = []
        for pub, v in list(d["publishers"].items()):
            v["head"] = [t for t in v["head"] if keep_template(t["words"], t["count"], False)]
            v["tail"] = [t for t in v["tail"] if keep_template(t["words"], t["count"], True)]
            if not v["head"] and not v["tail"]:
                del d["publishers"][pub]
                continue
            review += [f"{pub}\tĐẦU\t{t['count']}\t{len(t['words'])}\t{' '.join(t['words'])}" for t in v["head"]]
            review += [f"{pub}\tCUỐI\t{t['count']}\t{len(t['words'])}\t{' '.join(reversed(t['words']))}" for t in v["tail"]]
        a.out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        a.out.with_suffix(".review.txt").write_text("\n".join(review), encoding="utf-8")
        print(f"{len(d['publishers'])} báo, {len(review)} khuôn sau lọc lại")
        return 0
    files = sorted(glob.glob(str(a.data_root / "raw" / "ccnews_vi" / "*.parquet")))
    by_pub: dict[str, list] = collections.defaultdict(list)
    with Pool(a.jobs) as p:
        for part in p.imap_unordered(read_edges, files):
            for k, v in part.items():
                by_pub[k].extend(v)
    result, review = {}, []
    for pub, rows in sorted(by_pub.items(), key=lambda kv: -len(kv[1])):
        thr = max(a.min_count, int(a.min_share * len(rows)))
        head = learn_edge_templates([r[0] for r in rows], thr)
        tail = learn_edge_templates([r[1] for r in rows], thr)  # dãy đã đảo ngược: "words" là từ cuối bài đọc ngược
        head = [t for t in head if keep_template(t["words"], t["count"], False)]
        tail = [t for t in tail if keep_template(t["words"], t["count"], True)]
        if head or tail:
            result[pub] = {"n": len(rows), "head": head, "tail": [{"words": t["words"], "count": t["count"]} for t in tail]}
        for kind, lst in (("ĐẦU", head), ("CUỐI", tail)):
            for t in lst:
                words = t["words"] if kind == "ĐẦU" else list(reversed(t["words"]))
                review.append(f"{pub}\t{kind}\t{t['count']}\t{len(words)}\t{' '.join(words)}")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"version": 1, "min_count": a.min_count, "min_share": a.min_share, "publishers": result}, ensure_ascii=False, indent=1), encoding="utf-8")
    a.out.with_suffix(".review.txt").write_text("\n".join(review), encoding="utf-8")
    print(f"{len(result)} báo có khuôn, {len(review)} khuôn -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
