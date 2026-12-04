"""
AL-02: kiểm kê PDF `anle` (đủ / cắt cụt, trang, lớp chữ, trùng sha256, so với bản ViLA, đo D1). Cần chạy scripts/anle/extract.py --no-ocr trước.

Ví dụ:
    uv run python scripts/anle/inventory.py --data-root data     # in bảng và ghi data/processed/anle_inventory/inventory.json
"""

import argparse
import os
import sys
from pathlib import Path

sys.path[0] = str(Path(__file__).resolve().parents[2])

from vi_corpus.anle.inventory import build_inventory, format_inventory  # noqa: E402


def main() -> int:
    """Đọc tham số, tính kiểm kê, in và ghi file."""
    p = argparse.ArgumentParser(description="Kiểm kê PDF anle (AL-02).")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    args = p.parse_args()
    text = format_inventory(build_inventory(args.data_root))
    out = args.data_root / "processed" / "anle_inventory" / "inventory.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
