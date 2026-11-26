"""
Xếp hạng chất lượng chữ từng tài liệu giáo trình trong một run (xem vi_corpus/giao_trinh/rank_quality.py): sách nào còn chữ hỏng mà vẫn lọt qua.

Ví dụ:
    uv run --no-sync python scripts/giao_trinh/rank_quality.py --data-root $SEA_DATA_ROOT --run-name giao_trinh_full_20261125b
Chỉ đọc clean.parquet và checkpoint, chỉ CPU; ghi docs.csv + summary.json vào <root>/processed/giao_trinh_quality_rank/<run>/.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.giao_trinh import rank_quality as rq  # noqa: E402


def main() -> int:
    """Đo, in báo cáo; trả về 0, hoặc 1 nếu thiếu tập âm tiết."""
    p = argparse.ArgumentParser(description="Xếp hạng chất lượng chữ từng tài liệu giáo trình.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--run-name", required=True)
    p.add_argument("--syllables", type=Path, default=None, help="Mặc định <data-root>/processed/ocr_bakeoff/syllables.json.")
    p.add_argument("--top", type=int, default=25, help="Số tài liệu xấu nhất in ra.")
    p.add_argument("--limit", type=int, default=None, help="Chỉ đo khoảng N đoạn tiếng Việt đầu (chạy thử).")
    args = p.parse_args()
    try:
        summary, docs = rq.run(args.data_root, args.run_name, args.syllables, args.top, args.limit)
    except FileNotFoundError as e:
        print(e)
        return 1
    print(rq.render(summary, docs, args.top))
    print(f"\nBảng đầy đủ: {args.data_root}/processed/giao_trinh_quality_rank/{args.run_name}/docs.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
