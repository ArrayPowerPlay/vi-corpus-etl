"""
Dựng bảng tần suất từ (âm tiết) của bản án cbba cho bước ghép chữ tách (vi_corpus/cbba/clean.py, CB-D1) -> `configs/cbba/token_freq.json`.

Đếm token chỉ gồm chữ cái (chữ thường, NFC) trên mẫu dòng rải đều ở mọi file `documents-*.parquet`; giữ token có tần suất >= --min-count. Bảng chỉ để so
"mảnh ghép lại" với "mảnh đứng riêng": mảnh hiếm hơn nhiều so với từ ghép (vd "ản" so với "khoản") thì là mảnh bị tách. Không chứa chữ gốc của văn bản nào.

Ví dụ:
    uv run --no-sync python scripts/cbba/build_token_freq.py --data-root data --docs-per-file 2000
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

import pyarrow.parquet as pq  # noqa: E402

WORD = re.compile(r"[^\W\d_]+")


def main() -> int:
    """Đếm token trên mẫu và ghi bảng; in số token đã giữ."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default="data")
    parser.add_argument("--docs-per-file", type=int, default=2000)
    parser.add_argument("--min-count", type=int, default=3)
    parser.add_argument("--out", default="configs/cbba/token_freq.json")
    args = parser.parse_args()
    counts: Counter = Counter()
    files = sorted((Path(args.data_root) / "raw" / "cbba_toaan").glob("documents-*.parquet"))
    for path in files:
        pf = pq.ParquetFile(path)
        taken = 0
        for batch in pf.iter_batches(batch_size=500, columns=["markdown"]):
            if taken >= args.docs_per_file:
                break
            for text in batch.column(0).to_pylist()[:max(1, args.docs_per_file // 8)]:  # rải đều: mỗi lô 500 dòng lấy một phần
                counts.update(w.lower() for w in WORD.findall(unicodedata.normalize("NFC", text or "")))
                taken += 1
    kept = {w: n for w, n in counts.items() if n >= args.min_count}
    Path(args.out).write_text(json.dumps({"files": len(files), "docs_per_file": args.docs_per_file, "min_count": args.min_count, "freq": kept}, ensure_ascii=False), encoding="utf-8")
    print(f"giữ {len(kept)} token / {len(counts)}; tổng {sum(counts.values())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
