"""
Khoanh vùng sách scan mang lớp chữ OCR đời cũ của giáo trình (xem vi_corpus/giao_trinh/scan_layer.py). Chỉ đọc, chỉ CPU.

Ví dụ:
    uv run --no-sync python scripts/giao_trinh/scan_layer.py --data-root $SEA_DATA_ROOT [--jobs 16] [--limit 50]
Ghi <root>/processed/giao_trinh_scan_layer/docs.csv (mọi PDF, xếp theo scan_share giảm dần) và in báo cáo tóm tắt.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.giao_trinh import scan_layer as sl  # noqa: E402


def main() -> int:
    """Đo, in báo cáo; trả về 0."""
    p = argparse.ArgumentParser(description="Khoanh vùng sách scan có lớp chữ OCR đời cũ.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--jobs", type=int, default=8)
    p.add_argument("--limit", type=int, default=None, help="Chỉ đo N checkpoint đầu (chạy thử).")
    p.add_argument("--top", type=int, default=40)
    p.add_argument("--min-share", type=float, default=0.5)
    args = p.parse_args()
    rows = sl.run(args.data_root, args.jobs, args.limit)
    print(sl.render(rows, args.top, args.min_share))
    print(f"\nBảng đầy đủ: {args.data_root}/processed/giao_trinh_scan_layer/docs.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
