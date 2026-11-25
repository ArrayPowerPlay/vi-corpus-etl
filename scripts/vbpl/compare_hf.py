"""
So sitemap `vbpl.vn` với dataset HF `phap_luat` (V-20): ra các số của bảng E0 và danh sách ID ưu tiên crawl (V-22).

Cần: bản chụp sitemap trong `raw/vbpl/sitemap/` (chạy `crawl.py` một lần, hoặc `--refresh-sitemap`) và dataset đã tải
(`scripts/phap_luat/download.py`). Ghi vào `<data-root>/processed/vbpl_compare/`.
Ví dụ:
    uv run python scripts/vbpl/compare_hf.py --data-root /duong/dan/data --jobs 8
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.vbpl import sitemap as sm  # noqa: E402
from vi_corpus.vbpl.compare import run_compare  # noqa: E402
from vi_corpus.vbpl.storage import VbplPaths  # noqa: E402


def main() -> int:
    """Đọc tham số, chạy so sánh, in summary. Trả mã thoát (1 nếu thiếu sitemap hoặc dataset)."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--jobs", type=int, default=4, help="Số tiến trình đọc HTML của dataset (mặc định 4).")
    args = p.parse_args()
    root = args.data_root
    snap = sm.latest_snapshot(VbplPaths.for_root(root).raw)
    meta, content = [root / "raw/phap_luat/data" / f"{n}.parquet" for n in ("metadata", "content")]
    if snap is None or not meta.exists() or not content.exists():
        print(f"Thiếu dữ liệu: sitemap={snap}, {meta}, {content}", file=sys.stderr)
        return 1
    ids = [e["id"] for e in sm.load_entries(snap)]
    summary = run_compare(ids, meta, content, root / "processed/vbpl_compare", args.jobs)
    for k, v in summary.items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
