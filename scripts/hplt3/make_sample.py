"""
Dựng một data root thử cho hplt3_vi: rút ngẫu nhiên từng dòng trên mọi file interim/hplt3_vi/*.parquet, số dòng mỗi file tỉ lệ với cỡ file, ghi
<out>/interim/hplt3_vi/sample.parquet. Cần vì file HPLT sắp theo điểm WDS, chạy `--shard` trên vài row group cho mẫu rất lệch.

Ví dụ: uv run --no-sync python scripts/hplt3/make_sample.py --data-root data --out data/scratch/hplt3_vi_review/s1 --rows 20000 --seed 1
Rồi:   scripts/run_pipeline.py --data-root data/scratch/hplt3_vi_review/s1 --mix hplt3_vi=1 --take-all --shard 0/1
"""

import argparse
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


def sample_file(job: tuple[str, int, int]) -> pa.Table:
    """Rút `k` dòng ngẫu nhiên, rải đều trên các row group của một file."""
    path, k, seed = job
    rng = random.Random(f"{seed}:{Path(path).name}")
    pf = pq.ParquetFile(path)
    n = pf.metadata.num_row_groups
    picks: dict[int, int] = {}
    for _ in range(k):
        g = rng.randrange(n)
        picks[g] = picks.get(g, 0) + 1
    parts = []
    for g, count in sorted(picks.items()):
        table = pf.read_row_group(g)
        parts.append(table.take(pa.array(sorted(rng.sample(range(table.num_rows), min(count, table.num_rows))))))
    return pa.concat_tables(parts)


def main(argv: list[str] | None = None) -> int:
    """Lấy mẫu và ghi file; nối processed/ocr_bakeoff của data root gốc (danh sách âm tiết, từ không dấu)."""
    p = argparse.ArgumentParser(description="Dựng mẫu rải đều của HPLT 3.0 để chạy thử pipeline.")
    p.add_argument("--data-root", default="data")
    p.add_argument("--out", required=True)
    p.add_argument("--rows", type=int, default=20000)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=12)
    args = p.parse_args(argv)
    root, out = Path(args.data_root).resolve(), Path(args.out)
    files = sorted((root / "interim" / "hplt3_vi").glob("*.parquet"))
    sizes = [pq.ParquetFile(f).metadata.num_rows for f in files]
    jobs = [(str(f), round(args.rows * n / sum(sizes)), args.seed) for f, n in zip(files, sizes)]
    with ProcessPoolExecutor(args.jobs) as pool:
        table = pa.concat_tables(pool.map(sample_file, [j for j in jobs if j[1]]))
    (out / "interim" / "hplt3_vi").mkdir(parents=True, exist_ok=True)
    (out / "processed").mkdir(exist_ok=True)
    pq.write_table(table, out / "interim" / "hplt3_vi" / "sample.parquet", row_group_size=1000, compression="zstd")
    link = out / "processed" / "ocr_bakeoff"
    if not link.exists():
        link.symlink_to(root / "processed" / "ocr_bakeoff")
    print(f"{table.num_rows} dòng từ {len(files)} file -> {out}/interim/hplt3_vi/sample.parquet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
