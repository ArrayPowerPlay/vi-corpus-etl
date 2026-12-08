"""
Dedup vòng 2 cho kho dấu vân tay lớn (SEA ~175 triệu văn bản): cùng luật với scripts/dedup_global.py, bản mảng (vi_corpus.pipeline.dedup_scale).

Ví dụ:
    uv run --no-sync python scripts/dedup_global_scale.py --data-root data --out data/processed/dedup_global_scale
Chỉ đọc kho của các lần chạy CHÍNH THỨC (--runs, biểu thức chính quy trên tên lần chạy), nên kho còn sót của các lần chạy thử không che dữ liệu thật.
Kết quả: <out>/<run>.parquet cho từng lần chạy và <out>/_stats.json; áp bằng `run_pipeline.py --global-verdict <out>` (hoặc `VERDICT=<out> make pipeline-cpu ...
STEP=finalize`).
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vi_corpus.common.state import acquire_run_lock, setup_logging, write_json_atomic  # noqa: E402
from vi_corpus.pipeline.config import RunConfig  # noqa: E402
from vi_corpus.pipeline.dedup_scale import official_files, run_scale  # noqa: E402

OFFICIAL_RUNS = r"_full_s\d+of\d+$|^(anle_cpu_20261204c|giao_trinh_full_20261125b|tlvk_full_20261204)$"


def main() -> int:
    """Đọc tham số, chạy dedup vòng 2, ghi verdict theo lần chạy và thống kê; trả 1 nếu không có file kho nào."""
    p = argparse.ArgumentParser(description="Dedup vòng 2 cho kho lớn.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--runs", default=OFFICIAL_RUNS, help="Biểu thức chính quy chọn lần chạy (mặc định %(default)s).")
    p.add_argument("--out", type=Path, default=None, help="Thư mục verdict (mặc định <data-root>/processed/dedup_global_scale).")
    p.add_argument("--workers", type=int, default=16)
    args = p.parse_args()
    cfg = RunConfig(mix={})
    _lock = acquire_run_lock(args.data_root / "state" / "dedup_global")
    setup_logging(args.data_root / "logs", "dedup_global_scale")
    files = official_files(args.data_root / "state" / "dedup_index", args.runs)
    if not files:
        print("Không có file kho nào khớp --runs")
        return 1
    out = args.out or args.data_root / "processed" / "dedup_global_scale"
    stats = run_scale(files, out, cfg.fuzzy_threshold, cfg.priority, cfg.ident_thresholds, args.workers)
    write_json_atomic(out / "_stats.json", {"threshold": cfg.fuzzy_threshold, "priority": cfg.source_priority, "files": len(files), "groups": stats})
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
