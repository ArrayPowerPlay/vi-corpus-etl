"""
Tải phần tiếng Việt của FineWeb-2 (`HuggingFaceFW/fineweb-2`, `data/vie_Latn/train`, 30 file, ~130 GB) về `<data-root>/raw/fineweb2_vi/`.

Dùng chung downloader với SEA: ghim revision, kiểm kích thước + sha256, checkpoint từng file, `--status`.
Ví dụ:
    uv run python scripts/fineweb2/download.py --data-root /duong/dan/data --limit-files 1 --verify-sha256
    uv run python scripts/fineweb2/download.py --data-root /duong/dan/data --status
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.sea.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["fineweb2_vi"], "Tải FineWeb-2 tiếng Việt (HuggingFaceFW/fineweb-2)."))
