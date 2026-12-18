"""
CCN-02: lấy mẫu của `ccnews_vi` để chạy vòng thử – đọc – sửa (docs/design/QUY_TRINH_XU_LY_NGUON.md pha 2).

Mỗi file raw là một row group của một lô crawl theo thời gian, nên lấy mẫu rải đều: chia danh sách file (đã sắp theo năm) thành `--files` khoảng bằng nhau,
mỗi khoảng chọn ngẫu nhiên (theo --seed) một file, rồi mỗi file lấy ngẫu nhiên `--rows-per-file` dòng. Ghi một parquet cùng schema vào
`<out-root>/raw/ccnews_vi/sample.parquet`; chạy pipeline với `--data-root <out-root>` (data root riêng, không đụng `state/dedup_index/` thật).
Mỗi vòng đổi --seed để không chỉ sửa đúng cho một mẫu.

Chạy (CPU, vài chục giây):
    uv run --no-sync python scripts/ccnews/make_sample.py --data-root data --out-root data/scratch/ccnews_review/it1 --seed 11 [--files 40] [--rows-per-file 150]
"""

import argparse
import glob
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402


def main() -> int:
    """Chọn file rải đều, lấy dòng ngẫu nhiên, ghi parquet mẫu và in số bài theo năm."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    ap.add_argument("--out-root", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--files", type=int, default=40)
    ap.add_argument("--rows-per-file", type=int, default=150)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    files = sorted(glob.glob(str(a.data_root / "raw" / "ccnews_vi" / "*.parquet")))
    step = len(files) / a.files
    pick = [files[min(len(files) - 1, int(i * step + rng.random() * step))] for i in range(a.files)]
    tables = []
    for f in pick:
        t = pq.read_table(f)
        idx = sorted(rng.sample(range(t.num_rows), min(a.rows_per_file, t.num_rows)))
        tables.append(t.take(idx))
    out = a.out_root / "raw" / "ccnews_vi" / "sample.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    table = pa.concat_tables(tables)
    pq.write_table(table, out, row_group_size=1000)
    years = {}
    for d in table["published_date"].to_pylist():
        years[(d or "????")[:4]] = years.get((d or "????")[:4], 0) + 1
    print(f"{table.num_rows} bài từ {len(pick)} file -> {out}\nTheo năm: {dict(sorted(years.items()))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
