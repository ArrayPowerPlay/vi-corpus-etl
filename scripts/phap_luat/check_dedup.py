"""
Kiểm dedup của phap_luat / phap_luat_legacy (V-33): chọn ID cho lần chạy pipeline, rồi tổng hợp các cặp bị gộp để đọc tay.

Quy trình:
    uv run python scripts/phap_luat/check_dedup.py --data-root data make-ids
    uv run --no-sync python scripts/run_pipeline.py --data-root data --mix phap_luat=1,phap_luat_legacy=1 --ids-file data/processed/phap_luat_dedup_check/ids.txt \
        --embedder none --run-name phap_luat_dedupcheck --until dedup
    uv run python scripts/phap_luat/check_dedup.py --data-root data review --run-name phap_luat_dedupcheck
Kết quả ở `<data-root>/processed/phap_luat_dedup_check/`.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.vbpl.dedup_check import make_ids, review  # noqa: E402


def main() -> int:
    """Đọc tham số, chạy bước chọn ID hoặc bước tổng hợp, in số liệu."""
    ap = argparse.ArgumentParser(description="Kiểm dedup phap_luat (V-33).")
    ap.add_argument("--data-root", type=Path, default=Path("data"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("make-ids", help="chọn cặp site↔legacy và văn bản ngắn khuôn mẫu, ghi ids.txt")
    a.add_argument("--pairs", type=int, default=500)
    a.add_argument("--templates", type=int, default=400)
    b = sub.add_parser("review", help="tổng hợp cặp bị gộp của một lần chạy, ghi mẫu đọc tay")
    b.add_argument("--run-name", required=True)
    b.add_argument("--sample", type=int, default=100)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    res = make_ids(args.data_root, args.pairs, args.templates) if args.cmd == "make-ids" else review(args.data_root, args.run_name, args.sample)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
