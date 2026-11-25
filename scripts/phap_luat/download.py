"""
Tải bộ HF `th1nhng0/vietnamese-legal-documents` (nguồn `phap_luat`, V-21) về `<data-root>/raw/phap_luat/data/`.

Chỉ tải thư mục `data/` (metadata, content, relationships; ~0,8 GB); chưa tải `legacy/` (3,5 GB) vì K-30 chưa chốt.
Dùng chung downloader với SEA: ghim revision, kiểm kích thước + sha256, checkpoint từng file, `--status`.
Ví dụ:
    uv run python scripts/phap_luat/download.py --data-root /duong/dan/data --verify-sha256
    uv run python scripts/phap_luat/download.py --data-root /duong/dan/data --status
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.sea.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["phap_luat"], "Tải dataset HF phap_luat (th1nhng0/vietnamese-legal-documents)."))
