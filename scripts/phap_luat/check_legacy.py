"""
Kiểm `legacy_content` của HF `phap_luat` (K-30): trùng ID, trùng số hiệu, trùng chữ, phần chỉ có ở legacy.

Cần đã chạy `download_legacy.py` và `scripts/vbpl/merge_phap_luat.py`. Chỉ đọc raw, ghi vào
`<data-root>/processed/phap_luat_legacy_check/` (summary.json, review_sample.txt).
Ví dụ:
    uv run python scripts/phap_luat/check_legacy.py --data-root data [--sample 500]
"""

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.vbpl.legacy_check import probe_dedup, run_check  # noqa: E402


def main() -> int:
    """Đọc tham số, chạy phép kiểm và in số liệu chính."""
    ap = argparse.ArgumentParser(description="Kiểm legacy_content của phap_luat (K-30).")
    ap.add_argument("--data-root", type=Path, default=Path("data"))
    ap.add_argument("--sample", type=int, default=500, help="số văn bản mẫu mỗi nhóm khi so chữ")
    ap.add_argument("--seed", type=int, default=20261125)
    ap.add_argument("--dedup-probe", action="store_true",
                    help="thay vì kiểm đầy đủ: thử dedup mờ của pipeline trên --sample cặp (legacy, hiện tại) cùng số hiệu + ngày")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.dedup_probe:
        print(json.dumps(probe_dedup(args.data_root, sample=args.sample, seed=args.seed), ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(run_check(args.data_root, sample=args.sample, seed=args.seed), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
