"""
F0: kiểm raw của FinePDFs (finepdfs_edu_vi, finepdfs_vi): kích thước, số dòng, schema, cột điểm rỗng, độ lệch page_ends, Edu ⊂ bộ đầy đủ?

Chạy (CPU, vài phút):
    uv run python scripts/finepdfs/check_raw.py --data-root <root> [--sample-units 24]
Kết quả: <root>/processed/finepdfs_filter/check_raw.json (và tóm tắt trên màn hình).
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.common.state import setup_logging  # noqa: E402
from vi_corpus.finepdfs.check import check_all  # noqa: E402
from vi_corpus.finepdfs.layout import FILTER_DIR  # noqa: E402


def main() -> int:
    """Đọc tham số, chạy kiểm, in tóm tắt."""
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--sample-units", type=int, default=24, help="Số row group rải đều dùng đo page_ends (mặc định %(default)s).")
    args = p.parse_args()
    setup_logging(args.data_root / "logs", "finepdfs_check_raw")
    out = args.data_root / FILTER_DIR / "check_raw.json"
    res = check_all(args.data_root, out, args.sample_units)
    for key, r in res.items():
        if key == "edu_vs_full":
            print(f"\nEdu vs bộ đầy đủ: {r}")
            continue
        gb = sum(f["bytes"] for f in r["files"]) / 1e9
        print(f"\n{key}: {len(r['files'])} file, {gb:.1f} GB, {r['rows']:,} dòng, id duy nhất {r['ids']['unique']:,}/{r['ids']['total']:,}")
        print(f"  cột điểm khác null: {r['non_null_scores']}")
        print(f"  trang (mẫu {r['pages']['sampled_row_groups']} row group): { {k: v for k, v in r['pages'].items() if k != 'last_end_minus_len_clamped_to_50'} }")
    print(f"\nĐã ghi {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
