"""
Lọc file ít chữ kiểu slide khỏi raw/giao_trinh theo từng ngành (GT-19, xem vi_corpus/giao_trinh/slide_filter.py).

Ví dụ:
    # 1. đặc trưng từng file của một ngành (chỉ đọc) -> TSV để duyệt
    uv run --no-sync python scripts/giao_trinh/slide_filter.py --data-root $SEA_DATA_ROOT features --nganh "Điện - Điện tử" --out <tsv>
    # 2. xem trang mẫu của một file
    uv run --no-sync python scripts/giao_trinh/slide_filter.py --data-root $SEA_DATA_ROOT show 1a2b3c4d5e6f [--k 4]
    # 3. chuyển file bị bỏ ra removed/ + ghi state/giao_trinh/moves.csv (chạy thử trước bằng --dry-run)
    uv run --no-sync python scripts/giao_trinh/slide_filter.py --data-root $SEA_DATA_ROOT apply --nganh "..." --verdict <tsv> [--drop drop,review] [--dry-run]
Sau bước 3 cần xuất lại parquet (`scripts/giao_trinh/extract.py --export-only`) và chạy lại pipeline.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.giao_trinh import slide_filter as sf  # noqa: E402


def main() -> int:
    """Phân tích tham số và chạy lệnh con features / show / apply; trả mã thoát."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", type=Path, required=True, help="Thư mục dữ liệu (có raw/giao_trinh, interim/giao_trinh_text).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("features", help="Tính đặc trưng từng file của một ngành.")
    f.add_argument("--nganh", required=True)
    f.add_argument("--out", type=Path, required=True)
    s = sub.add_parser("show", help="In trang mẫu của một file.")
    s.add_argument("sha")
    s.add_argument("--k", type=int, default=4)
    a = sub.add_parser("apply", help="Chuyển file bị bỏ ra removed/ và gỡ checkpoint.")
    a.add_argument("--nganh", required=True)
    a.add_argument("--verdict", type=Path, required=True, help="TSV có cột sha, verdict, reason.")
    a.add_argument("--drop", default="drop", help="Các verdict bị bỏ, cách nhau bởi dấu phẩy.")
    a.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.cmd == "features":
        rows = sf.features(args.data_root, args.nganh)
        sf.write_tsv(rows, args.out)
        print(f"{len(rows)} file -> {args.out}")
    elif args.cmd == "show":
        print(sf.sample_pages(args.data_root, args.sha, k=args.k))
    else:
        rows = sf.read_verdicts(args.verdict, set(args.drop.split(",")))
        print(json.dumps(sf.apply_moves(args.data_root, args.nganh, rows, dry_run=args.dry_run), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
