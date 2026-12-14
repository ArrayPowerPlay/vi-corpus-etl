"""
Dựng một data root thử cho hplt2_vi: rút ngẫu nhiên từng DÒNG trên nhiều file raw (giữ mọi cột) thành một file parquet trong
<out>/raw/hplt2_vi/. Cần vì một row group của HPLT gom trang cùng site, nên chạy `--shard` trên raw thật cho mẫu rất lệch.

Ví dụ: uv run --no-sync python scripts/hplt2/make_sample.py --data-root data --out data/scratch/hplt2_vi_review/s1 --files 200 --rows 100 --seed 1
Rồi:   scripts/run_pipeline.py --data-root data/scratch/hplt2_vi_review/s1 --mix hplt2_vi=1 --take-all
"""

import argparse
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


def sample_file(job: tuple[str, int, int]) -> pa.Table:
    """Rút `k` dòng ngẫu nhiên của một file (mỗi dòng ở một row group ngẫu nhiên khác nhau khi đủ row group)."""
    path, k, seed = job
    rng = random.Random(f"{seed}:{Path(path).parent.name}/{Path(path).name}")
    pf = pq.ParquetFile(path)
    groups = rng.sample(range(pf.metadata.num_row_groups), min(k, pf.metadata.num_row_groups))
    per_group = max(1, k // len(groups))
    parts = []
    for g in groups:
        table = pf.read_row_group(g)
        parts.append(table.take(pa.array(sorted(rng.sample(range(table.num_rows), min(per_group, table.num_rows))))))
    return pa.concat_tables(parts)


def main(argv: list[str] | None = None) -> int:
    """Lấy mẫu và ghi <out>/raw/hplt2_vi/sample.parquet; nối processed/ocr_bakeoff của data root gốc (danh sách âm tiết, từ không dấu)."""
    p = argparse.ArgumentParser(description="Dựng mẫu rải đều của HPLT 2.0 để chạy thử pipeline.")
    p.add_argument("--data-root", default="data")
    p.add_argument("--out", required=True)
    p.add_argument("--files", type=int, default=200)
    p.add_argument("--rows", type=int, default=100, help="số dòng mỗi file")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=48)
    args = p.parse_args(argv)
    root, out = Path(args.data_root).resolve(), Path(args.out)
    files = sorted(str(f) for f in (root / "raw" / "hplt2_vi").glob("*/*.parquet"))
    picked = sorted(random.Random(args.seed).sample(files, min(args.files, len(files))))
    with ProcessPoolExecutor(args.jobs) as pool:
        table = pa.concat_tables(pool.map(sample_file, [(f, args.rows, args.seed) for f in picked]))
    (out / "raw" / "hplt2_vi").mkdir(parents=True, exist_ok=True)
    (out / "processed").mkdir(exist_ok=True)
    pq.write_table(table, out / "raw" / "hplt2_vi" / "sample.parquet", row_group_size=1000, compression="zstd")
    link = out / "processed" / "ocr_bakeoff"
    if not link.exists():
        link.symlink_to(root / "processed" / "ocr_bakeoff")
    print(f"{table.num_rows} dòng từ {len(picked)} file -> {out}/raw/hplt2_vi/sample.parquet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
