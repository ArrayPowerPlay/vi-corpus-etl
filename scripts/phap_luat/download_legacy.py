"""
Tải phần `legacy/` của bộ HF `th1nhng0/vietnamese-legal-documents` (K-30) về `<data-root>/raw/phap_luat_legacy/legacy/`.

Gồm `legacy/content.parquet` (≈ 3,5 GB, 518.235 văn bản chữ thuần) và `legacy/metadata.parquet` (≈ 51 MB).
Dùng chung downloader với SEA: ghim revision, kiểm kích thước + sha256, checkpoint từng file, `--status`.
Ví dụ:
    uv run python scripts/phap_luat/download_legacy.py --data-root /duong/dan/data --verify-sha256
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.sea.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["phap_luat_legacy"], "Tải legacy_content của dataset HF phap_luat (K-30)."))
