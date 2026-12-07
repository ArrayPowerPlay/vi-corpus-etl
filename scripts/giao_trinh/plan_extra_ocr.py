"""
Đếm trước số trang giáo trình mà ngưỡng GT-15 (tín hiệu oov + oddchar) sẽ đưa thêm đi OCR GPU (xem vi_corpus/giao_trinh/plan_extra_ocr.py).

Ví dụ:
    uv run --no-sync python scripts/giao_trinh/plan_extra_ocr.py --data-root $SEA_DATA_ROOT [--jobs 32] [--limit 50]
Chỉ CPU, chỉ đọc checkpoint `interim/giao_trinh_text/`; ghi <root>/processed/giao_trinh_extra_ocr/{summary.json,pages.csv} và in tóm tắt.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.giao_trinh.plan_extra_ocr import OUT_DIR, run  # noqa: E402


def main() -> int:
    """Chạy lập kế hoạch và in tóm tắt; trả mã thoát 0."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", type=Path, required=True, help="Thư mục dữ liệu (có interim/giao_trinh_text/).")
    ap.add_argument("--jobs", type=int, default=16, help="Số tiến trình CPU.")
    ap.add_argument("--limit", type=int, default=None, help="Chỉ xét N checkpoint đầu (thử nhanh).")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    s = run(args.data_root, jobs=args.jobs, limit=args.limit)
    print(json.dumps({k: v for k, v in s.items() if k != "top_docs"}, ensure_ascii=False, indent=1))
    print("Tài liệu nhiều trang OCR thêm nhất:")
    for d in s["top_docs"][:15]:
        print(f"  {d['extra']:5d} / {d['pages']:5d} trang  {d['path']}")
    print(f"Kết quả: {args.data_root / OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
