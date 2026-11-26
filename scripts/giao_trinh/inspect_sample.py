"""
Lấy mẫu đoạn giáo trình từ một run pipeline để đọc bằng mắt và đối chiếu với file PDF gốc (xem vi_corpus/giao_trinh/inspect_sample.py).

Ví dụ:
    uv run --no-sync python scripts/giao_trinh/inspect_sample.py --data-root data --run-name giao_trinh_full_20261120 --n 5
    ... --status rejected:quality --reason low_alpha --n 5        # đoạn bị loại: loại có đúng không?
    ... --contains ñ --lang vi --n 5                             # tìm lỗi cụ thể
    ... --nganh "Điện - Điện tử" --band C --n 10
Chỉ đọc, không ghi gì. In ra màn hình; muốn lưu: chuyển hướng `> mau.txt`.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.giao_trinh import inspect_sample as ins  # noqa: E402


def main() -> int:
    """Chọn mẫu theo bộ lọc rồi in từng đoạn kèm nguồn gốc; trả về 0, hoặc 1 nếu không có đoạn nào khớp."""
    p = argparse.ArgumentParser(description="Xem mẫu đoạn giáo trình kèm file gốc và trang PDF để đối chiếu.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--run-name", required=True, help="Tên run, ví dụ giao_trinh_full_20261120.")
    p.add_argument("--status", default="kept", help="kept (mặc định) | rejected:quality | rejected:duplicate | all.")
    p.add_argument("--lang", default=None, help="Lọc theo ngôn ngữ của đoạn (vi, en ...).")
    p.add_argument("--band", default=None, help="Lọc theo band chất lượng (A, B, C, D).")
    p.add_argument("--nganh", default=None, help="Tên ngành đúng như trong cột nganh.")
    p.add_argument("--reason", default=None, help="Một mã trong reason_codes (ví dụ low_alpha, digit_heavy, garbled_font).")
    p.add_argument("--contains", default=None, help="Chuỗi phải có trong text (ví dụ ñ).")
    p.add_argument("-n", "--n", type=int, default=5)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--max-chars", type=int, default=1200)
    args = p.parse_args()
    run_dir = args.data_root / "processed" / "pipeline_runs" / args.run_name
    ids = ins.select_chunks(run_dir, args.status, args.lang, args.band, args.nganh, args.reason, args.contains, args.n, args.seed)
    if not ids:
        print("Không có đoạn nào khớp bộ lọc.")
        return 1
    index = ins.checkpoint_index(args.data_root)
    for k, doc_id in enumerate(ids, 1):
        print(f"===== [{k}/{len(ids)}] " + "=" * 60)
        print(ins.describe_chunk(run_dir, args.data_root, doc_id, index, args.max_chars))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
