"""
Kiểm thô raw của ccnews_vi (pha 0): chỉ đọc metadata và vài cột nhỏ, không sửa raw.

In ra: số file, số dòng so với `_manifest.jsonl` (4.464.638 dòng tiếng Việt), schema 15 cột có đủ không,
số ô rỗng của cột chính (`plain_text`, `publisher`, `title`, `requested_url`), số URL trùng, số `language` khác "vi".
Thoát 1 nếu có chỗ lệch so với manifest hoặc schema.

Chạy: uv run --no-sync python scripts/ccnews/check_raw.py --data-root data
"""

import argparse
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

EXPECTED = ["requested_url", "plain_text", "published_date", "title", "tags", "categories", "author", "sitename", "image_url",
            "language", "language_score", "responded_url", "publisher", "warc_path", "crawl_date"]


def main() -> int:
    """Duyệt mọi file parquet của raw/ccnews_vi, đối chiếu manifest, in kết quả; trả mã thoát."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-root", default="data")
    root = Path(ap.parse_args().data_root) / "raw" / "ccnews_vi"
    manifest = {}
    for line in (root / "_manifest.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            manifest[rec["file"]] = rec
    files = sorted(root.glob("*.parquet"))
    bad, rows, nonvi, nulls, urls = [], 0, 0, {c: 0 for c in ("plain_text", "publisher", "title", "requested_url")}, set()
    dup = 0
    for f in files:
        pf = pq.ParquetFile(f)
        if [c for c in EXPECTED if c not in pf.schema_arrow.names]:
            bad.append(f"{f.name}: thiếu cột")
        n = pf.metadata.num_rows
        rows += n
        if f.name not in manifest or manifest[f.name]["rows_vi"] != n:
            bad.append(f"{f.name}: số dòng {n} khác manifest")
        t = pq.read_table(f, columns=["language", "plain_text", "publisher", "title", "requested_url"]).to_pydict()
        nonvi += sum(1 for x in t["language"] if x != "vi")
        for c in nulls:
            nulls[c] += sum(1 for x in t[c] if not x)
        for u in t["requested_url"]:
            if u in urls:
                dup += 1
            urls.add(u)
    print(f"file {len(files)} / manifest {len(manifest)}; dòng {rows:,}; language khác vi: {nonvi}; ô rỗng: {nulls}; URL trùng: {dup:,}")
    for b in bad[:20]:
        print("LỆCH:", b)
    return 1 if bad or nonvi or len(files) != len(manifest) else 0


if __name__ == "__main__":
    sys.exit(main())
