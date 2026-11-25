"""
Gộp dataset HF `phap_luat` với crawl `vbpl` theo quy tắc NS-31 (V-23): ghi `processed/phap_luat/phap_luat_merged.parquet`.

Quy tắc và các cột: xem docstring của `vi_corpus/vbpl/merge.py`. Raw không bị sửa. Chạy sau khi crawl xong
(`scripts/vbpl/crawl.py`), nhưng chạy thử được ở mọi lúc: ID chưa crawl được tính là `site_not_crawled` và lấy bản dataset.
Ví dụ:
    uv run python scripts/vbpl/merge_phap_luat.py --data-root /duong/dan/data --jobs 8
    uv run python scripts/vbpl/merge_phap_luat.py --data-root /duong/dan/data --limit 2000     # chạy thử
"""

import argparse
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.common.state import setup_logging  # noqa: E402
from vi_corpus.vbpl import sitemap as sm  # noqa: E402
from vi_corpus.vbpl.compare import read_id_column  # noqa: E402
from vi_corpus.vbpl.merge import SHORTER_RATIO, run_merge  # noqa: E402
from vi_corpus.vbpl.storage import VbplPaths  # noqa: E402


def main() -> int:
    """Đọc tham số, gộp, in báo cáo. Trả mã thoát (1 nếu thiếu sitemap hoặc dataset)."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--jobs", type=int, default=4, help="Số tiến trình (mặc định 4).")
    p.add_argument("--shorter-ratio", type=float, default=SHORTER_RATIO,
                   help=f"Ngưỡng quy tắc 4 (K-31, mặc định {SHORTER_RATIO}).")
    p.add_argument("--limit", type=int, default=None, help="Chỉ gộp N ID đầu (chạy thử).")
    p.add_argument("--out", type=Path, default=None, help="File parquet đầu ra (mặc định processed/phap_luat/phap_luat_merged.parquet).")
    args = p.parse_args()
    root = args.data_root
    paths = VbplPaths.for_root(root)
    snap = sm.latest_snapshot(paths.raw)
    meta, content = [root / "raw/phap_luat/data" / f"{n}.parquet" for n in ("metadata", "content")]
    if snap is None or not meta.exists() or not content.exists():
        print(f"Thiếu dữ liệu: sitemap={snap}, {meta}, {content}", file=sys.stderr)
        return 1
    setup_logging(paths.logs, "phap_luat_merge")
    ids = [e["id"] for e in sm.load_entries(snap)]
    out = args.out or root / "processed/phap_luat/phap_luat_merged.parquet"
    report = run_merge(paths, ids, read_id_column(meta), content, out, args.jobs, args.shorter_ratio, args.limit)
    logging.getLogger("vi_corpus").info("Xong: %s", out)
    for k, v in report.items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
