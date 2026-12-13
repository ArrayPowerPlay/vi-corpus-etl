"""
Dedup vòng 2 cho kho lớn, bản LSH TUẦN TỰ: giống scripts/dedup_global_scale.py nhưng 16 băng LSH chạy lần lượt trong một tiến trình, không tạo Pool `fork`.

Lý do (2026-12-12): ở ~228 triệu văn bản, tiến trình dedup_global_scale.py (RSS ~216 GB: riêng ma trận chữ ký 228 triệu x 128 x 4 byte ~ 117 GB) dừng sau bước "đã xếp ưu tiên"
trong nhân hệ điều hành hàng giờ: thời gian CPU người dùng đứng yên (~673 giây), thời gian nhân tăng đều, không đọc / ghi, không có tiến trình con, hai lần chạy liên tiếp
(6 giờ 45 phút bị tắt; lần sau > 1 giờ). Tiến trình ở ngay trước `mp.get_context("fork").Pool(...)` của `dedup_scale.fuzzy_pairs`. Bản này tránh `fork` ở bước đó.
Kết quả không đổi: tập cặp gần trùng là hợp của các băng nên không phụ thuộc thứ tự băng. Các bước khác (đọc kho, ghi verdict) vẫn dùng `--workers`.
Không sửa mã dùng chung: thay hàm `fuzzy_pairs` và `_band_worker` của vi_corpus.pipeline.dedup_scale ngay trong script này.

Ví dụ:
    uv run --no-sync python scripts/dedup_global_scale_seq.py --data-root data --out data/processed/dedup_global_scale_news_seq --workers 16
Kết quả thực tế (2026-12-12, 240,8 triệu dòng kho, 228 triệu văn bản sống): chạy xong sau ~3 giờ kể từ bước xếp ưu tiên với `--interleave --no-thp`; ba lần chạy trước (bản gốc có fork, bản tuần tự không có hai cờ này) đứng yên trong nhân hàng giờ. Nguyên nhân chưa xác định: giả thuyết THP đã thử và bị bác (cấp phát 40 GB bằng NumPy mặc định chỉ 14,6 giây).
Khoá chạy riêng (`state/dedup_global_seq`) nên chạy song song được với dedup_global_scale.py; đừng cho hai bản ghi vào cùng thư mục --out.
"""

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vi_corpus.common.state import acquire_run_lock, setup_logging, write_json_atomic  # noqa: E402
from vi_corpus.pipeline import dedup_scale  # noqa: E402
from vi_corpus.pipeline.config import RunConfig  # noqa: E402
from vi_corpus.pipeline.dedup_scale import official_files, run_scale  # noqa: E402

OFFICIAL_RUNS = r"_full_s\d+of\d+$|^(anle_cpu_20261204c|giao_trinh_full_20261125b|tlvk_full_20261204)$"
logger = logging.getLogger("vi_corpus")  # logger mà setup_logging gắn handler; tên khác thì dòng log bị nuốt (lỗi của bản đầu, 2026-12-12)


def _numa_interleave(disable_thp: bool) -> None:
    """
    Xin nhân phân bổ bộ nhớ xen kẽ giữa mọi nút NUMA (set_mempolicy MPOL_INTERLEAVE) và, nếu `disable_thp`, tắt trang lớn trong suốt cho tiến trình (prctl PR_SET_THP_DISABLE).

    Máy có 8 nút NUMA (~128 GB mỗi nút) và numa_balancing bật; tiến trình ~230 GB trải trên nhiều nút nên dễ rơi vào di chuyển / thu hồi trang kéo dài trong nhân.
    Cả hai lời gọi chỉ ảnh hưởng tiến trình này và các tiến trình con; lỗi (không có quyền, không có nút) chỉ ghi cảnh báo.
    """
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    nodes = sorted(int(p.name[4:]) for p in Path("/sys/devices/system/node").glob("node[0-9]*"))
    mask = ctypes.c_ulong(sum(1 << n for n in nodes))
    r = libc.syscall(238, 3, ctypes.byref(mask), ctypes.c_ulong(max(nodes) + 2))  # SYS_set_mempolicy (x86-64), MPOL_INTERLEAVE = 3
    logger.info("set_mempolicy(INTERLEAVE, nút %s) -> %s%s", nodes, r, "" if r == 0 else f" errno={ctypes.get_errno()}")
    if disable_thp:
        r = libc.prctl(41, 1, 0, 0, 0)  # PR_SET_THP_DISABLE
        logger.info("prctl(PR_SET_THP_DISABLE) -> %s", r)


def _patch_sequential_lsh() -> None:
    """Ép `fuzzy_pairs` chạy các băng tuần tự (workers=1) và ghi log thời gian từng băng."""
    original_pairs = dedup_scale.fuzzy_pairs
    original_band = dedup_scale._band_worker
    t0 = time.time()
    done = {"n": 0}

    def band(band_index: int):
        """Chạy một băng LSH và ghi log (số cặp tìm được, giây từ lúc bắt đầu pha LSH)."""
        codes = original_band(band_index)
        done["n"] += 1
        logger.info("LSH tuần tự %d/%d băng, %d cặp trong băng (%.0fs)", done["n"], dedup_scale.BANDS, len(codes), time.time() - t0)
        return codes

    def sequential_pairs(sigs, idents, base, ident_thresholds, workers):
        """Như dedup_scale.fuzzy_pairs nhưng workers=1 (không fork)."""
        logger.info("LSH tuần tự: %d chữ ký, %d băng, không fork", len(sigs), dedup_scale.BANDS)
        return original_pairs(sigs, idents, base, ident_thresholds, 1)

    dedup_scale._band_worker = band
    dedup_scale.fuzzy_pairs = sequential_pairs


def main() -> int:
    """Đọc tham số, chạy dedup vòng 2 với LSH tuần tự, ghi verdict theo lần chạy và thống kê; trả 1 nếu không có file kho nào."""
    p = argparse.ArgumentParser(description="Dedup vòng 2 cho kho lớn (LSH tuần tự, không fork).")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--runs", default=OFFICIAL_RUNS, help="Biểu thức chính quy chọn lần chạy (mặc định %(default)s).")
    p.add_argument("--out", type=Path, required=True, help="Thư mục verdict (bắt buộc, khác thư mục của dedup_global_scale.py đang chạy).")
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--interleave", action="store_true", help="Phân bổ bộ nhớ xen kẽ giữa các nút NUMA (set_mempolicy).")
    p.add_argument("--no-thp", action="store_true", help="Tắt trang lớn trong suốt (THP) cho tiến trình (cùng --interleave).")
    args = p.parse_args()
    cfg = RunConfig(mix={})
    _lock = acquire_run_lock(args.data_root / "state" / "dedup_global_seq")
    setup_logging(args.data_root / "logs", "dedup_global_scale_seq")
    files = official_files(args.data_root / "state" / "dedup_index", args.runs)
    if not files:
        print("Không có file kho nào khớp --runs")
        return 1
    if args.interleave:
        _numa_interleave(args.no_thp)
    _patch_sequential_lsh()
    stats = run_scale(files, args.out, cfg.fuzzy_threshold, cfg.priority, cfg.ident_thresholds, args.workers)
    write_json_atomic(args.out / "_stats.json", {"threshold": cfg.fuzzy_threshold, "priority": cfg.source_priority, "files": len(files), "groups": stats})
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
