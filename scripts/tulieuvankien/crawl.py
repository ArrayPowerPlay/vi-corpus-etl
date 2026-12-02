"""
Crawl `tulieuvankien.dangcongsan.vn` về `<data-root>/raw/tulieuvankien/` (NS-50, TL-02): danh mục, sách, tin, PDF.

Có checkpoint (manifest + file ghi nguyên tử + khoá chạy): bị ngắt thì chạy lại đúng lệnh. Chạy bằng `nohup`/`tmux`.
Ví dụ:
    uv run python scripts/tulieuvankien/crawl.py --data-root /duong/dan/data --limit-docs 5 --only dang   # chạy thử
    uv run python scripts/tulieuvankien/crawl.py --data-root /duong/dan/data                              # cả kho
    uv run python scripts/tulieuvankien/crawl.py --data-root /duong/dan/data --status
Mã thoát: 0 xong, 1 còn việc lỗi, 2 trang đổi cấu trúc, 3 WAF chặn.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.tulieuvankien.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
