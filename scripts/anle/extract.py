"""
Trích chữ từ PDF gốc của `anle` (bản án, quyết định, án lệ): PyMuPDF từng trang, trang scan / hỏng font OCR bằng chuỗi VLM; xuất Parquet.

Đọc <data-root>/raw/anle/pdf/*.pdf, ghi interim/anle_text/<sha256>.json (checkpoint theo PDF) và processed/anle/anle.parquet.
Dùng chung logic với VJOL / VISTA (vi_corpus/vjol/cli.py); file này chỉ truyền bố cục anle. Xem tham số bằng --help.

Ví dụ:
    uv run python scripts/anle/extract.py --data-root data --no-ocr            # CPU, không OCR (trang scan để needs_ocr)
    uv run python scripts/anle/extract.py --data-root data --status
"""

import sys
from pathlib import Path

# Thay thư mục script (sys.path[0]) bằng gốc repo, như scripts/vjol/extract.py.
sys.path[0] = str(Path(__file__).resolve().parents[2])

from vi_corpus.anle.layout import ANLE_LAYOUT  # noqa: E402
from vi_corpus.anle.records import iter_records  # noqa: E402
from vi_corpus.vjol.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(ANLE_LAYOUT, iter_records))
