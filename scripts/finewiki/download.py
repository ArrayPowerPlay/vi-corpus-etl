"""
Tải phần tiếng Việt của FineWiki (`HuggingFaceFW/finewiki`, `data/viwiki/`, 2 file, ~2,2 GB) về `<data-root>/raw/finewiki_vi/`.

Revision được ghim ở `DatasetSpec.revision` (WK-01, NS-75). Dùng chung downloader với SEA:
kiểm kích thước + sha256, checkpoint từng file, `--status`.
Ví dụ:
    uv run python scripts/finewiki/download.py --data-root /duong/dan/data --verify-sha256
    uv run python scripts/finewiki/download.py --data-root /duong/dan/data --status
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.sea.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["finewiki_vi"], "Tải FineWiki tiếng Việt (HuggingFaceFW/finewiki)."))
