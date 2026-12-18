"""
Đổi mọi file raw/hplt3_vi/*.jsonl.zst sang interim/hplt3_vi/*.parquet (vi_corpus/hplt3/convert.py). File đã đổi thì bỏ qua, chạy lại là làm tiếp.

Ví dụ: uv run --no-sync python scripts/hplt3/convert.py --data-root data --jobs 12
"""

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.hplt3.convert import convert_file  # noqa: E402


def one(src: Path, out_dir: Path, allow_truncated: bool) -> str:
    """Đổi một file, trả một dòng báo cáo."""
    dst = out_dir / (src.name.split(".")[0] + ".parquet")
    if dst.exists():
        return f"{src.name}: đã có {dst.name}, bỏ qua"
    return f"{src.name}: {convert_file(src, dst, allow_truncated)} dòng -> {dst.name}"


def main(argv: list[str] | None = None) -> int:
    """Đổi song song mọi file raw."""
    p = argparse.ArgumentParser(description="Đổi raw HPLT 3.0 (jsonl.zst) sang parquet.")
    p.add_argument("--data-root", default="data")
    p.add_argument("--jobs", type=int, default=12)
    p.add_argument("--allow-truncated", action="store_true", help="chấp nhận file cụt (chỉ dùng cho mẫu thử tải một đoạn đầu)")
    args = p.parse_args(argv)
    root = Path(args.data_root)
    files = sorted((root / "raw" / "hplt3_vi").glob("*.jsonl.zst"))
    if not files:
        print(f"Không thấy file .jsonl.zst trong {root}/raw/hplt3_vi")
        return 1
    with ProcessPoolExecutor(args.jobs) as pool:
        for line in pool.map(partial(one, out_dir=root / "interim" / "hplt3_vi", allow_truncated=args.allow_truncated), files):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
