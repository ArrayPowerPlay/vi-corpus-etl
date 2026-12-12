"""
TM-02: lấy mẫu cân bằng theo báo của `tmnam20_news` để chạy vòng thử – đọc – sửa (docs/design/QUY_TRINH_XU_LY_NGUON.md pha 2).

`--shard I/N` của run_pipeline chia theo row group đếm liên tục qua thư mục, nên một phần nhỏ chỉ rơi vào 1–2 báo. Script này lấy từ MỖI báo một số row group ngẫu nhiên
(theo --seed) rồi ghi thành parquet cùng schema vào `<out-root>/raw/tmnam20_news/<báo>/train-sample.parquet`; chạy pipeline với `--data-root <out-root>` (data root riêng, không
đụng `state/dedup_index/` thật). Mỗi vòng đổi --seed để không chỉ sửa đúng cho một mẫu.

Chạy (CPU, vài chục giây):
    uv run --no-sync python scripts/tmnam20_news/make_sample.py --data-root <root> --out-root /var/tmp/tmnam20_trial/it1 --seed 11 [--groups-per-site 3] [--big-groups 6]
`--big-groups` áp cho vietnamnet và laodong (nguồn lớn nhất); các báo khác lấy `--groups-per-site` row group (tối đa bằng số row group có).
"""

import argparse
import os
import random
import sys
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from vi_corpus.common.registry import SOURCES  # noqa: E402
from vi_corpus.sea.reader import source_files  # noqa: E402

BIG_SITES = ("vietnamnet", "laodong")


def main() -> int:
    """Đọc tham số, chọn row group ngẫu nhiên mỗi báo, ghi parquet mẫu; in số bài mỗi báo."""
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--out-root", type=Path, required=True, help="Data root riêng của vòng thử (tạo raw/tmnam20_news/<báo>/ trong đó).")
    p.add_argument("--seed", type=int, default=11)
    p.add_argument("--groups-per-site", type=int, default=3)
    p.add_argument("--big-groups", type=int, default=6)
    args = p.parse_args()
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    spec = SOURCES["tmnam20_news"]
    rng = random.Random(args.seed)
    by_site: dict[str, list[tuple[Path, int]]] = {}
    for path in source_files(spec, args.data_root):
        n = pq.ParquetFile(path).metadata.num_row_groups
        by_site.setdefault(path.parent.name, []).extend((path, g) for g in range(n))
    total = 0
    for site, groups in sorted(by_site.items()):
        want = args.big_groups if site in BIG_SITES else args.groups_per_site
        pick = sorted(rng.sample(groups, min(want, len(groups))), key=lambda x: (str(x[0]), x[1]))
        tables = [pq.ParquetFile(path).read_row_group(g) for path, g in pick]
        table = pa.concat_tables(tables)
        out = args.out_root / spec.path / site / "train-sample.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, out, row_group_size=1000)
        total += table.num_rows
        print(f"{site:12s} {table.num_rows:6d} bài từ {len(pick)} row group")
    print(f"Tổng {total} bài -> {args.out_root / spec.path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
