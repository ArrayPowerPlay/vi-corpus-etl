"""
Crawl `vbpl.vn` về `<data-root>/raw/vbpl/` (NS-24, V-02): JSON gateway nguyên byte, PDF, SSR dự phòng / đối chiếu.

Có checkpoint (manifest + file ghi nguyên tử + khoá chạy): bị ngắt thì chạy lại đúng lệnh. Chạy bằng `nohup`/`tmux`.
Ví dụ:
    uv run python scripts/vbpl/crawl.py --data-root /duong/dan/data --limit-docs 20          # chạy thử
    uv run python scripts/vbpl/crawl.py --data-root /duong/dan/data --with-pdf                # cả kho + PDF
    uv run python scripts/vbpl/crawl.py --data-root /duong/dan/data --ids-file order.txt     # theo thứ tự ưu tiên
    uv run python scripts/vbpl/crawl.py --data-root /duong/dan/data --status
Mã thoát: 0 xong, 1 còn việc lỗi, 2 hợp đồng gateway sai, 3 WAF chặn.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from vi_corpus.vbpl.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
